"""Native Windows arrow placement, undo/redo, PDF save and reopen."""
import ctypes as C
from ctypes import wintypes as W
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid

from benchmark import api, connect, frame, request, IDLE

EXE = Path("dist/SumatraPDF.exe").resolve()
SOURCE = Path("Snap-plan.pdf").resolve()
SHOTS = Path("shots").resolve()

# PrintWindow in the same hosted desktop as the rest of the native screenshots.
CAPTURE = r"""
Add-Type -AssemblyName System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class Shot {
 [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, [Out] int[] rect);
 [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
 [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
'@
[void][Shot]::SetProcessDPIAware()
$h=[IntPtr]([long]$env:PDFKA_SHOT_HWND)
$r=[int[]]::new(4)
if (![Shot]::GetWindowRect($h,$r)) { throw 'Cannot get arrow screenshot bounds' }
$b=[Drawing.Bitmap]::new(($r[2]-$r[0]),($r[3]-$r[1]))
$g=[Drawing.Graphics]::FromImage($b)
$dc=$g.GetHdc()
$ok=[Shot]::PrintWindow($h,$dc,2)
$g.ReleaseHdc($dc)
$g.Dispose()
try {
 if (!$ok) { throw 'Arrow screenshot failed' }
 $b.Save($env:PDFKA_SHOT_PATH,[Drawing.Imaging.ImageFormat]::Png)
} finally { $b.Dispose() }
"""

def capture(h, name):
    subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", CAPTURE],
                   env=dict(os.environ, PDFKA_SHOT_HWND=str(h),
                            PDFKA_SHOT_PATH=str(SHOTS / (name + ".png"))),
                   check=True, timeout=30)


def styles(pipe):
    dump = request(pipe, 74, ["line-styles", 0, 0])
    return [(int(a), int(b)) for a, b in re.findall(r"line styles=(\d+),(\d+)", dump)], dump


def expect(pipe, expected, label):
    actual, dump = styles(pipe)
    assert sorted(actual) == sorted(expected), f"{label}: {dump}"
    return dump


def run(u, pdf, profile, reopened):
    profile.mkdir()
    name = "pdfka-arrow-" + uuid.uuid4().hex
    proc = subprocess.Popen([str(EXE), "-for-testing", "-lang", "ru", "-appdata",
                             str(profile), "-dbg-control", name, "-view", "single page",
                             "-zoom", "fitpage", str(pdf)],
                            env=dict(os.environ, SUMATRA_WORKSPACE_PROTOTYPE="1"))
    timer = threading.Timer(120, proc.kill)
    timer.daemon = True
    timer.start()
    try:
        with connect(proc, name) as pipe:
            request(pipe, IDLE)
            h = frame(u, proc)
            u.SendMessageW(h, 0x112, 0xF030, 0)  # maximize
            request(pipe, IDLE)
            canvas = u.FindWindowExW(h, None, "SUMATRA_PDF_CANVAS", None)
            assert canvas
            if reopened:
                expect(pipe, [(0, 0), (0, 5)], "reopened PDF")
                capture(h, "arrow-reopened")
                return

            rc = W.RECT()
            assert u.GetWindowRect(canvas, C.byref(rc))
            w, height = rc.right-rc.left, rc.bottom-rc.top
            def point(x, y):
                return (int(w*x), int(height*y))
            def mouse(p, click=False):
                x, y = p
                lparam = (y << 16) | x
                u.SendMessageW(canvas, 0x200, 0, lparam)
                if click:
                    u.SendMessageW(canvas, 0x201, 1, lparam)
                    u.SendMessageW(canvas, 0x202, 0, lparam)
                time.sleep(.25)
            def invoke(definition):
                request(pipe, 87, [definition])
                time.sleep(.35)
                request(pipe, IDLE)

            expect(pipe, [], "clean fixture")
            # The exact same native custom command is used by the More menu.
            invoke("CmdCreateAnnotLine arrow")
            mouse(point(.37, .36), True)
            mouse(point(.65, .43))
            expect(pipe, [], "preview must not create an annotation")
            capture(h, "arrow-preview")
            mouse(point(.65, .43), True)
            request(pipe, IDLE)
            expect(pipe, [(0, 5)], "closed arrow tip")
            capture(h, "arrow-created")
            # Ordinary Line stays ordinary and the preset does not leak.
            invoke("CmdCreateAnnotLine")
            mouse(point(.36, .62), True)
            mouse(point(.64, .67), True)
            request(pipe, IDLE)
            expect(pipe, [(0, 0), (0, 5)], "plain line beside arrow")
            invoke("CmdUndo")
            expect(pipe, [(0, 5)], "undo")
            invoke("CmdRedo")
            expect(pipe, [(0, 0), (0, 5)], "redo")
            invoke("CmdSaveAnnotations")
            expect(pipe, [(0, 0), (0, 5)], "after saving")
            capture(h, "arrow-saved")
    finally:
        try:
            if proc.poll() is None:
                u.SendMessageW(frame(u, proc), 0x10, 0, 0)
                proc.wait(4)
        except (RuntimeError, subprocess.TimeoutExpired):
            proc.kill()
        finally:
            timer.cancel()


if __name__ == "__main__":
    SHOTS.mkdir(exist_ok=True)
    u = api()
    with tempfile.TemporaryDirectory(prefix="pdfka-arrow-") as directory:
        root = Path(directory)
        pdf = root / "Arrow-test.pdf"
        shutil.copyfile(SOURCE, pdf)
        run(u, pdf, root / "first", False)
        run(u, pdf, root / "reopened", True)
    print("PASS: native arrow, preview, plain line isolation, undo/redo, save and reload")
