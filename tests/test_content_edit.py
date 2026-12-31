"""Windows smoke test for PDFka's native page-content mode and round-trip."""
import os
import re
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path
from ctypes import wintypes as W
import ctypes as C
from benchmark import api, connect, frame, request, IDLE
from test_arrow import capture, EXE, SHOTS
from test_callout import find_editor

NEW = "Проверено 2027"
LINE = re.compile(r"(\d+) (\w+) bbox=([^ ]+) bg=(\d) size=([^ ]+) text='(.*)'")

def fixture(path):
    stream = b"BT /F1 18 Tf 72 700 Td (Original text) Tj ET\nBT /F1 18 Tf 72 650 Td (Keep this line) Tj ET\n0.2 0.4 0.8 rg 72 400 150 70 re f\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(b"%d 0 obj\n" % i + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(b"xref\n0 %d\n0000000000 65535 f \n" % len(offsets))
    for offset in offsets[1:]:
        pdf.extend(b"%010d 00000 n \n" % offset)
    pdf.extend(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(offsets), xref))
    path.write_bytes(pdf)

def run(u, pdf, profile, reopened=None):
    profile.mkdir()
    name = "pdfka-content-" + uuid.uuid4().hex
    proc = subprocess.Popen([str(EXE), "-for-testing", "-lang", "ru", "-appdata", str(profile),
                            "-dbg-control", name, "-view", "single page", "-zoom", "fitpage", str(pdf)],
                            env=dict(os.environ, SUMATRA_WORKSPACE_PROTOTYPE="1"))
    timer = threading.Timer(150, proc.kill)
    timer.daemon = True
    timer.start()
    try:
        with connect(proc, name) as pipe:
            def idle():
                request(pipe, IDLE)

            def invoke(cmd):
                request(pipe, 87, [cmd])
                time.sleep(.35)
                idle()

            def ce(*args):
                return request(pipe, 203, [str(a) for a in args])

            def items():
                raw = ce("list", 1)
                result = []
                for line in raw.splitlines()[1:]:
                    m = LINE.fullmatch(line)
                    assert m, raw
                    result.append((int(m[1]), m[2], tuple(map(float,m[3].split(","))), m[5], m[6]))
                return result

            idle()
            h = frame(u, proc)
            u.SendMessageW(h, 0x112, 0xF030, 0)
            idle()
            canvas = u.FindWindowExW(h, None, "SUMATRA_PDF_CANVAS", None)
            assert canvas
            original = items()
            assert len(original) == 3, original
            if reopened is not None:
                assert original == reopened, (original, reopened)
                capture(h, "content-reopened")
                return

            text = next(e for e in original if e[4] == "Original text")
            neighbor = next(e for e in original if e[4] == "Keep this line")
            shape = next(e for e in original if e[1] == "path")
            invoke("CmdToggleEditContent")
            assert "on=1" in ce("state")
            ce("select",1,text[0])
            idle()
            capture(h, "content-text-selected")
            x,y,w,height = map(int,ce("selrect").split()[1:])
            pos = (x+w//2,y+height//2)
            rc = W.RECT()
            assert u.GetWindowRect(canvas,C.byref(rc))
            u.SetCursorPos(rc.left+pos[0],rc.top+pos[1])
            lp = (pos[1]<<16)|pos[0]
            for msg,wp in [(0x200,0),(0x201,1),(0x202,0),(0x203,1),(0x202,0)]:
                u.SendMessageW(canvas,msg,wp,lp)
            idle()
            assert "editing=1" in ce("state"), ce("state")
            edit = find_editor(u, canvas, text[4])
            assert edit
            value = C.create_unicode_buffer(NEW)
            assert u.SendMessageW(edit, 0x000C, 0, C.addressof(value))
            capture(h, "content-text-editing")
            u.SendMessageW(edit, 0x0100, 13, 0)
            idle()
            assert "editing=0" in ce("state"), ce("state")
            changed = items()
            # MuPDF may extract a visible inter-word space in a fallback font
            # as U+00A0. Check exact wording, preserve the raw extracted text
            # for undo/redo and reopen comparisons below.
            assert any(e[4].replace("\u00a0", " ") == NEW for e in changed) and not any(e[4] == text[4] for e in changed), changed
            assert neighbor in changed and shape in changed, changed

            ce("select",1,shape[0])
            idle()
            capture(h, "content-vector-selected")
            ce("move",1,shape[0],40,25)
            idle()
            moved = items()
            target = next(e for e in moved if e[1] == "path")
            assert abs(target[2][0]-shape[2][0]-40)<0.1 and abs(target[2][1]-shape[2][1]-25)<0.1
            assert [e for e in moved if e[1]=="text"] == [e for e in changed if e[1]=="text"]
            invoke("CmdUndo")
            assert items() == changed
            invoke("CmdRedo")
            assert items() == moved
            ce("select",1,target[0])
            idle()
            capture(h, "content-vector-moved")

            # Use the native content engine for the scale transaction. Then
            # exercise keyboard input through the real canvas message queue.
            assert ce("scale",1,target[0],1.25,1.5).startswith("OK")
            idle()
            resized = items()
            scaled = next(e for e in resized if e[1] == "path")
            expected = (target[2][0], target[2][1], target[2][2]*1.25, target[2][3]*1.5)
            assert all(abs(a-b)<0.1 for a,b in zip(scaled[2], expected)), (scaled, expected)
            assert [e for e in resized if e[1]=="text"] == [e for e in moved if e[1]=="text"]
            invoke("CmdUndo")
            assert items() == moved
            invoke("CmdRedo")
            assert items() == resized
            ce("select",1,scaled[0])
            idle()
            capture(h, "content-vector-resized")

            u.PostMessageW.argtypes = [W.HWND,W.UINT,W.WPARAM,W.LPARAM]
            u.PostMessageW.restype = W.BOOL
            def key(vk):
                assert u.PostMessageW(canvas,0x0100,vk,0)
                time.sleep(.4)
                idle()

            key(0x27)  # Right: one PDF point.
            nudged = items()
            nudge = next(e for e in nudged if e[1] == "path")
            assert abs(nudge[2][0]-scaled[2][0]-1)<0.1, (scaled,nudge)
            assert all(abs(a-b)<0.1 for a,b in zip(nudge[2][1:],scaled[2][1:])), (scaled,nudge)
            assert [e for e in nudged if e[1]=="text"] == [e for e in resized if e[1]=="text"]
            invoke("CmdUndo")
            assert items() == resized

            ce("select",1,scaled[0])
            key(0x2E)  # Delete, not the debug deletion endpoint.
            deleted = items()
            assert len(deleted) == len(resized)-1 and not any(e[1]=="path" for e in deleted), deleted
            assert [e[1:] for e in deleted] == [e[1:] for e in resized if e[1]=="text"], deleted
            assert "sel=0:-1" in ce("state")
            capture(h, "content-vector-deleted")
            invoke("CmdUndo")
            assert items() == resized
            invoke("CmdRedo")
            assert items() == deleted
            invoke("CmdUndo")
            assert items() == resized
            invoke("CmdToggleEditContent")
            assert "on=0" in ce("state")
            invoke("CmdSaveAnnotations")
            return resized
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=5)

if __name__ == "__main__":
    SHOTS.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pdfka-content-") as directory:
        root = Path(directory)
        pdf = root/"content.pdf"
        fixture(pdf)
        u = api()
        result = run(u,pdf,root/"first")
        run(u,pdf,root/"second",result)
    print("PASS: native text retype, Cyrillic, vector move/scale/nudge/delete, undo/redo and saved PDF round-trip")
