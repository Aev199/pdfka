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

def run(u, pdf, profile, saved):
    profile.mkdir()
    name = "pdfka-callout-" + uuid.uuid4().hex
    proc = subprocess.Popen([str(EXE), "-for-testing", "-lang", "ru", "-appdata", str(profile),
                             "-dbg-control", name, "-view", "single page", "-zoom", "fitpage", str(pdf)],
                            env=dict(os.environ, SUMATRA_WORKSPACE_PROTOTYPE="1"))
    timer = threading.Timer(150, proc.kill)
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
                    continue
                rc=W.RECT()
                assert u.GetWindowRect(canvas,C.byref(rc))
                w,height=rc.right-rc.left,rc.bottom-rc.top
                tip=(int(w*.42),int(height*.34))
                box=(int(w*.54),int(height*.56))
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
                capture(h, f"callout-editing-{page}")
                u.SendMessageW(edit, 0x0102, 10, 0) # Ctrl+Enter delivered as LF
                request(pipe, IDLE)
                assert editor_state(pipe) == (0, ""), "In-place editor stayed open"
                actual=callouts(pipe)[page]
                assert actual[0]==5 and actual[-1]==note, actual
                assert abs(actual[3]-tip[0])<=2 and abs(actual[4]-tip[1])<=2, (actual,tip)
                result[page]=actual
                capture(h,f"callout-created-{page}")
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
    print("PASS: genuine callout placement, text, target on rotated pages, save and reload")
