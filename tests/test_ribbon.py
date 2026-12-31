"""Native Windows ribbon navigation, command dispatch and compact layout."""
import ctypes as C
from ctypes import wintypes as W
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
import uuid

from benchmark import api, connect, frame, request, IDLE
from test_arrow import capture, EXE, SHOTS
from test_content_edit import fixture

NAMES = ("home", "view", "measure", "markup", "edit", "document")
COUNTS = (5, 12, 4, 12, 3, 7)

def state(pipe):
    dump = request(pipe, 74, ["ribbon", 0, 0])
    active = re.search(r"active=(\d+)", dump)
    assert active, dump
    tabs = {int(m[0]): tuple(map(int, m[1:])) for m in re.findall(
        r"tab=(\d+) rect=(-?\d+),(-?\d+),(\d+),(\d+)", dump)}
    actions = [tuple(map(int, m)) for m in re.findall(
        r"action=(\d+),(-?\d+),(\d+) enabled=(\d+) rect=(-?\d+),(-?\d+),(\d+),(\d+)", dump)]
    assert set(tabs) == set(range(len(NAMES))), dump
    return int(active[1]), tabs, actions

def run(u, pdf, profile):
    profile.mkdir()
    name = "pdfka-ribbon-" + uuid.uuid4().hex
    proc = subprocess.Popen([str(EXE), "-for-testing", "-lang", "ru", "-appdata", str(profile),
                            "-dbg-control", name, "-view", "single page", "-zoom", "fitpage", str(pdf)],
                            env=dict(os.environ, SUMATRA_WORKSPACE_PROTOTYPE="1"))
    timer = threading.Timer(200, proc.kill)
    timer.daemon = True
    timer.start()
    try:
        with connect(proc, name) as pipe:
            def idle():
                time.sleep(.25)
                request(pipe, IDLE)

            idle()
            h = frame(u, proc)
            u.SendMessageW(h, 0x112, 0xF030, 0)
            idle()
            ribbon = u.FindWindowExW(h, None, "PDFKA_WORKSPACE", None)
            assert ribbon

            def click(r):
                x, y, w, height = r
                assert w > 0 and height > 0, r
                x += w // 2
                y += height // 2
                rc = W.RECT()
                assert u.GetWindowRect(ribbon, C.byref(rc))
                u.SetCursorPos(rc.left + x, rc.top + y)
                lp = (y << 16) | x
                for msg, wp in [(0x200,0), (0x201,1), (0x202,0)]:
                    u.SendMessageW(ribbon, msg, wp, lp)
                idle()

            def verify(i):
                active, tabs, actions = state(pipe)
                assert active == i and len(actions) == COUNTS[i], (i, active, actions)
                assert all(a[2] == i for a in actions), actions
                rc = W.RECT()
                assert u.GetWindowRect(ribbon, C.byref(rc))
                for x,y,w,height in list(tabs.values()) + [a[4:] for a in actions]:
                    assert w > 0 and height > 0, (x,y,w,height)
                    assert x >= 0 and y >= 0 and x+w <= rc.right-rc.left and y+height <= rc.bottom-rc.top, (x,y,w,height)
                return tabs, actions

            tabs, _ = verify(0)
            for i, label in enumerate(NAMES):
                if i:
                    click(tabs[i])
                tabs, actions = verify(i)
                capture(h, "ribbon-" + label)
            click(tabs[4])
            tabs, actions = verify(4)
            edit = next(a for a in actions if a[0] == 655)
            assert edit[3] == 1
            click(edit[4:])
            assert "on=1" in request(pipe, 203, ["state"])
            capture(h, "ribbon-edit-active")
            click(edit[4:])
            assert "on=0" in request(pipe, 203, ["state"])

            u.SendMessageW(h, 0x112, 0xF120, 0)
            assert u.SetWindowPos(h, None, 0, 0, 720, 700, 4)
            idle()
            tabs, _ = verify(4)
            for i in (3, 1, 0, 2, 4, 5):
                click(tabs[i])
                tabs, _ = verify(i)
                if i == 3:
                    capture(h, "ribbon-narrow-markup")
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=5)

if __name__ == "__main__":
    SHOTS.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pdfka-ribbon-") as directory:
        root = Path(directory)
        pdf = root / "ribbon.pdf"
        fixture(pdf)
        run(api(), pdf, root / "profile")
    print("PASS: native ribbon tabs, command isolation, page editing toggle and narrow-window accessibility")
