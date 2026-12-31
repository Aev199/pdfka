"""Native callout placement and PDF persistence, including intrinsic page rotation."""
import ctypes as C
from ctypes import wintypes as W
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path
from benchmark import api, connect, frame, request, IDLE
from test_arrow import capture, EXE, SHOTS

SOURCE = Path("Geometry-plan.pdf").resolve()
PATTERN = r"callout page=(\d+) style=(\d+) tip=([\d.e+-]+),([\d.e+-]+) screen=(-?\d+),(-?\d+) text=([^\r\n]*)"

def callouts(pipe):
    dump = request(pipe, 74, ["callout", 0, 0])
    return {int(p): (int(style),float(x),float(y),int(sx),int(sy),text)
            for p,style,x,y,sx,sy,text in re.findall(PATTERN, dump)}

def editor_state(pipe):
    dump = request(pipe, 74, ["callout", 0, 0])
    match = re.search(r"freeTextEdit active=(\d) rect=(-?\d+),(-?\d+),(\d+),(\d+) text=([^\r\n]*)", dump)
    assert match, dump
    return int(match[1]), match[6]

def find_editor(u, canvas, expected):
    # The canvas also contains unrelated Edit children. Match the live box's
    # text as the upstream FreeText integration test does.
    child = None
    while True:
        child = u.FindWindowExW(canvas, child, "Edit", None)
        if not child:
            return None
        length = u.SendMessageW(child, 0x000E, 0, 0) # WM_GETTEXTLENGTH
        buf = C.create_unicode_buffer(length + 1)
        u.SendMessageW(child, 0x000D, len(buf), C.addressof(buf)) # WM_GETTEXT
        if buf.value == expected:
            return child

# Compare the real stroke during editing against the committed native appearance,
# using the clean page to exclude existing drawing lines. Probe only the half
# nearest the tip, well away from the editable text box.
LEADER_CHECK = r"""
Add-Type -AssemblyName System.Drawing
$clean = [Drawing.Bitmap]::new($env:PDFKA_CLEAN)
$editing = [Drawing.Bitmap]::new($env:PDFKA_EDITING)
$created = [Drawing.Bitmap]::new($env:PDFKA_CREATED)
try {
    $r = @($env:PDFKA_PROBE.Split(',') | ForEach-Object { [int]$_ })
    $expected = 0
    $visible = 0
    for ($y=[Math]::Max(0,$r[1]); $y -lt [Math]::Min($created.Height,$r[3]); $y++) {
        for ($x=[Math]::Max(0,$r[0]); $x -lt [Math]::Min($created.Width,$r[2]); $x++) {
            $a = $clean.GetPixel($x,$y)
            $b = $created.GetPixel($x,$y)
            if ($a.R -lt 235 -or $a.G -lt 235 -or $a.B -lt 235) { continue }
            if ($b.R -gt 210 -or $b.G -gt 210 -or $b.B -gt 210) { continue }
            $expected++
            $c = $editing.GetPixel($x,$y)
            if ($c.R -le 210 -and $c.G -le 210 -and $c.B -le 210) { $visible++ }
        }
    }
    if ($expected -lt 20 -or $visible -lt 0.8*$expected) {
        throw "Callout leader not preserved during editing: $visible/$expected pixels"
    }
    Write-Host "PASS: native leader visible during editing ($visible/$expected pixels)"
} finally {
    $clean.Dispose()
    $editing.Dispose()
    $created.Dispose()
}
"""

def verify_leader(u, h, canvas, page, tip, box):
    fr, cr = W.RECT(), W.RECT()
    assert u.GetWindowRect(h,C.byref(fr)) and u.GetWindowRect(canvas,C.byref(cr))
    x, y = cr.left-fr.left, cr.top-fr.top
    mx, my = (tip[0]+box[0])//2, (tip[1]+box[1])//2
    probe = (x+min(tip[0],mx)-10, y+min(tip[1],my)-10,
             x+max(tip[0],mx)+10, y+max(tip[1],my)+10)
    subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", LEADER_CHECK],
                   env=dict(os.environ, PDFKA_CLEAN=str(SHOTS/f"callout-clean-{page}.png"),
                            PDFKA_EDITING=str(SHOTS/f"callout-editing-{page}.png"),
                            PDFKA_CREATED=str(SHOTS/f"callout-created-{page}.png"),
                            PDFKA_PROBE=",".join(map(str,probe))), check=True, timeout=30)

def run(u, pdf, profile, saved):
    profile.mkdir()
    name = "pdfka-callout-" + uuid.uuid4().hex
    proc = subprocess.Popen([str(EXE), "-for-testing", "-lang", "ru", "-appdata", str(profile),
                             "-dbg-control", name, "-view", "single page", "-zoom", "fitpage", str(pdf)],
                            env=dict(os.environ, SUMATRA_WORKSPACE_PROTOTYPE="1"))
    timer = threading.Timer(200, proc.kill)
    timer.daemon = True
    timer.start()
    completed = False
    try:
        with connect(proc, name) as pipe:
            request(pipe, IDLE)
            h = frame(u, proc)
            u.SendMessageW(h, 0x112, 0xF030, 0)
            request(pipe, IDLE)
            canvas = u.FindWindowExW(h, None, "SUMATRA_PDF_CANVAS", None)
            assert canvas
            def invoke(command):
                request(pipe, 87, [command])
                time.sleep(.35)
                request(pipe, IDLE)
            def mouse(p, click=False):
                x,y=p
                lp=(y<<16)|x
                u.SendMessageW(canvas,0x200,0,lp)
                if click:
                    u.SendMessageW(canvas,0x201,1,lp)
                    u.SendMessageW(canvas,0x202,0,lp)
                time.sleep(.25)
            if saved is not None:
                # Existing FreeText opens its editor only in markup mode.
                invoke("CmdToggleEditPDF")
            result={}
            for page in (1,2):
                if page==2:
                    invoke("CmdGoToNextPage")
                if saved is not None:
                    actual=callouts(pipe)[page]
                    expected=saved[page]
                    assert actual[0]==5 and actual[-1]==expected[-1]
                    assert abs(actual[1]-expected[1])<.05 and abs(actual[2]-expected[2])<.05
                    capture(h,f"callout-reopened-{page}")
                    # Double-click the actual persisted text rectangle, change
                    # it, then cancel; the original contents and tip must stay.
                    dump = request(pipe, 74, ["callout", 0, 0])
                    m = re.search(r"type=FreeText page="+str(page)+r" rect=[^\n]+? screen=(-?\d+),(-?\d+),(\d+),(\d+)", dump)
                    assert m, dump
                    x, y, w, height = map(int, m.groups())
                    pos = (x+w//2, y+height//2)
                    mouse(pos, True)
                    lp = (pos[1]<<16)|pos[0]
                    u.SendMessageW(canvas, 0x203, 1, lp) # WM_LBUTTONDBLCLK
                    u.SendMessageW(canvas, 0x202, 0, lp)
                    request(pipe, IDLE)
                    assert editor_state(pipe) == (1, expected[-1]), editor_state(pipe)
                    edit = find_editor(u, canvas, expected[-1])
                    assert edit
                    draft = C.create_unicode_buffer("Отменить изменение")
                    assert u.SendMessageW(edit, 0x000C, 0, C.addressof(draft))
                    assert editor_state(pipe) == (1, draft.value)
                    u.SendMessageW(edit, 0x0100, 27, 0) # WM_KEYDOWN Escape
                    request(pipe, IDLE)
                    assert editor_state(pipe) == (0, "")
                    assert callouts(pipe)[page] == actual
                    capture(h,f"callout-cancelled-{page}")
                    continue
                rc=W.RECT()
                assert u.GetWindowRect(canvas,C.byref(rc))
                w,height=rc.right-rc.left,rc.bottom-rc.top
                tip=(int(w*.42),int(height*.34))
                box=(int(w*.54),int(height*.56))
                capture(h,f"callout-clean-{page}")
                invoke("CmdCreateAnnotFreeText callout")
                mouse(tip,True)
                mouse(box)
                assert page not in callouts(pipe), "Preview created a permanent annotation"
                capture(h,f"callout-preview-{page}")
                mouse(box,True)
                request(pipe,IDLE)
                # Automatic in-place text editing is part of the existing FreeText workflow.
                active, placeholder = editor_state(pipe)
                assert active and placeholder, (active, placeholder)
                edit = find_editor(u, canvas, placeholder)
                assert edit, "No matching live in-place callout text editor"
                note = "Проверить узел " + str(page)
                value = C.create_unicode_buffer(note)
                assert u.SendMessageW(edit, 0x000C, 0, C.addressof(value)), "WM_SETTEXT failed"
                assert editor_state(pipe) == (1, note), "The live edit box did not receive the text"
                request(pipe, IDLE)
                capture(h, f"callout-editing-{page}")
                u.SendMessageW(edit, 0x0102, 10, 0) # Ctrl+Enter delivered as LF
                request(pipe, IDLE)
                assert editor_state(pipe) == (0, ""), "In-place editor stayed open"
                actual=callouts(pipe)[page]
                assert actual[0]==5 and actual[-1]==note, actual
                assert abs(actual[3]-tip[0])<=2 and abs(actual[4]-tip[1])<=2, (actual,tip)
                result[page]=actual
                capture(h,f"callout-created-{page}")
                verify_leader(u, h, canvas, page, tip, box)
            if saved is None:
                invoke("CmdSaveAnnotations")
            completed = True
            return result
    finally:
        try:
            if proc.poll() is None:
                if completed:
                    # Do not block in SendMessage if a save prompt appears.
                    u.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
                    u.PostMessageW.restype = W.BOOL
                    u.PostMessageW(frame(u, proc), 0x10, 0, 0)
                    proc.wait(4)
                else:
                    proc.kill()
                    proc.wait(4)
        except (RuntimeError,subprocess.TimeoutExpired):
            proc.kill()
        finally:
            timer.cancel()

if __name__=="__main__":
    SHOTS.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pdfka-callout-") as directory:
        root=Path(directory)
        pdf=root/"Callout-test.pdf"
        shutil.copyfile(SOURCE,pdf)
        u=api()
        saved=run(u,pdf,root/"first",None)
        run(u,pdf,root/"second",saved)
    print("PASS: genuine callout placement, text, target on rotated pages, visible leader, save, reload and cancel edit")
