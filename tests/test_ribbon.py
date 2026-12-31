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
COUNTS = (12, 12, 4, 12, 3, 7)
GROUPS = (range(0,4), range(4,7), range(7,9), range(9,12), range(12,14), range(14,16))

def state(pipe):
    dump = request(pipe, 74, ["ribbon", 0, 0])
    active = re.search(r"active=(\d+)", dump)
    assert active, dump
    tabs = {int(m[0]): tuple(map(int, m[1:])) for m in re.findall(
        r"tab=(\d+) rect=(-?\d+),(-?\d+),(\d+),(\d+)", dump)}
    actions = [tuple(map(int, m)) for m in re.findall(
        r"action=(\d+),(-?\d+),(\d+) enabled=(\d+) rect=(-?\d+),(-?\d+),(\d+),(\d+)", dump)]
    groups = {int(m[0]): tuple(map(int, m[1:])) for m in re.findall(
        r"group=(\d+) rect=(-?\d+),(-?\d+),(\d+),(\d+)", dump)}
    assert set(tabs) == set(range(len(NAMES))), dump
    quick = {int(m[0]): tuple(map(int, m[1:])) for m in re.findall(
        r"quick=(\d+) enabled=\d rect=(-?\d+),(-?\d+),(\d+),(\d+)", dump)}
    assert set(quick) == {0,1,2}, dump
    for i,(x,y,w,height) in quick.items():
        assert x >= 0 and y >= 0 and w > 0 and height > 0, dump
        for bx,by,bw,bh in list(tabs.values())+[v for j,v in quick.items() if i != j]:
            assert x+w <= bx or bx+bw <= x or y+height <= by or by+bh <= y, dump
    drop = re.search(r"dropdown=(\d+),(\d+),(\d+),(\d+)", dump)
    edit = next((a for a in actions if a[0] == 655), None)
    assert bool(drop) == bool(edit), dump
    if edit:
        dx,dy,dw,dh = map(int,drop.groups())
        x,y,w,height = edit[4:]
        assert x+w//2 < dx and dx+dw == x+w and dy == y and height == dh and dw >= 16, dump
    return int(active[1]), tabs, actions, groups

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
                active, tabs, actions, groups = state(pipe)
                assert active == i and len(actions) == COUNTS[i], (i, active, actions)
                assert all(a[2] == i for a in actions), actions
                assert set(groups) == set(GROUPS[i]), groups
                def inside(a, b):
                    x,y,w,h = a
                    bx,by,bw,bh = b
                    return bx <= x and by <= y and x+w <= bx+bw and y+h <= by+bh
                for a in actions:
                    assert sum(inside(a[4:], g) for g in groups.values()) == 1, (a, groups)
                for group in groups.values():
                    assert any(inside(a[4:], group) for a in actions), group
                if i != 2:
                    heights = [a[-1] for a in actions]
                    assert max(heights) >= 1.5*min(heights), heights
                for j, a in enumerate(actions):
                    x,y,w,h = a[4:]
                    for b in actions[j+1:]:
                        bx,by,bw,bh = b[4:]
                        assert x+w <= bx or bx+bw <= x or y+h <= by or by+bh <= y, (a,b)
                rc = W.RECT()
                assert u.GetWindowRect(ribbon, C.byref(rc))
                for x,y,w,height in list(tabs.values()) + list(groups.values()) + [a[4:] for a in actions]:
                    assert w > 0 and height > 0, (x,y,w,height)
                    assert x >= 0 and y >= 0 and x+w <= rc.right-rc.left and y+height <= rc.bottom-rc.top, (x,y,w,height)
                return tabs, actions

            def modes(content, markup, measure):
                dump = request(pipe, 74, ["ribbon", 0, 0])
                assert f"modes content={content} markup={markup} measure={measure}" in dump, dump

            # Preserve a real native screenshot even if a later assertion fails.
            capture(h, "ribbon-home")
            tabs, actions = verify(0)
            modes(0, 0, -1)
            quick_edit = next(a for a in actions if a[0] == 655)
            click(quick_edit[4:])
            assert "on=1" in request(pipe, 203, ["state"])
            click(quick_edit[4:])
            assert "on=0" in request(pipe, 203, ["state"])
            for i, label in enumerate(NAMES):
                if i:
                    click(tabs[i])
                capture(h, "ribbon-" + label)
                tabs, actions = verify(i)
            click(tabs[4])
            tabs, actions = verify(4)
            edit = next(a for a in actions if a[0] == 655)
            assert edit[3] == 1
            click(edit[4:])
            assert "on=1" in request(pipe, 203, ["state"])
            capture(h, "ribbon-edit-active")
            # Changing the tab does not exit a tool. Activating a different
            # tool does, and must repaint its selected button.
            click(tabs[3])
            tabs, actions = verify(3)
            modes(1, 0, -1)
            markup = next(a for a in actions if a[0] == 489)
            click(markup[4:])
            modes(0, 1, -1)
            capture(h, "ribbon-markup-active")
            click(tabs[4])
            tabs, actions = verify(4)
            edit = next(a for a in actions if a[0] == 655)
            click(edit[4:])
            modes(1, 0, -1)
            click(tabs[2])
            tabs, actions = verify(2)
            length = next(a for a in actions if a[:2] == (560, 0))
            click(length[4:])
            modes(0, 0, 0)
            capture(h, "ribbon-measure-active")
            click(tabs[4])
            tabs, actions = verify(4)
            edit = next(a for a in actions if a[0] == 655)
            click(edit[4:])
            modes(1, 0, -1)
            click(edit[4:])
            modes(0, 0, -1)

            u.SendMessageW(h, 0x112, 0xF120, 0)
            assert u.SetWindowPos(h, None, 0, 0, 720, 700, 4)
            idle()
            tabs, _ = verify(4)
            for i in (3, 1, 0, 2, 4, 5):
                click(tabs[i])
                tabs, _ = verify(i)
                if i in (0, 3):
                    capture(h, "ribbon-narrow-" + NAMES[i])
            # The split arrow must open a native menu, even in the narrow layout.
            # Post the release because TrackPopupMenu enters a modal loop.
            click(tabs[0])
            dump = request(pipe, 74, ["ribbon", 0, 0])
            x,y,w,dy = map(int,re.search(r"dropdown=(\d+),(\d+),(\d+),(\d+)",dump).groups())
            x,y = x+w//2,y+dy//2
            rc = W.RECT()
            assert u.GetWindowRect(ribbon,C.byref(rc))
            u.SetCursorPos(rc.left+x,rc.top+y)
            lp = (y << 16) | x
            u.SendMessageW(ribbon, 0x200, 0, lp)
            u.SendMessageW(ribbon, 0x201, 1, lp)
            u.PostMessageW.argtypes = [W.HWND,W.UINT,W.WPARAM,W.LPARAM]
            u.PostMessageW.restype = W.BOOL
            assert u.PostMessageW(ribbon, 0x202, 0, lp)
            u.GetMenuItemCount.argtypes = [W.HMENU]
            u.GetMenuItemCount.restype = C.c_int
            tid = u.GetWindowThreadProcessId(h,None)
            deadline = time.monotonic()+4
            menu = None
            while time.monotonic()<deadline and not menu:
                popup = u.FindWindowExW(None,None,"#32768",None)
                while popup:
                    if u.GetWindowThreadProcessId(popup,None) == tid:
                        menu = u.SendMessageW(popup,0x01e1,0,0)  # MN_GETHMENU
                        if menu:
                            break
                    popup = u.FindWindowExW(None,popup,"#32768",None)
                time.sleep(.05)
            assert menu and u.GetMenuItemCount(menu) == 4, (menu,dump)
            assert u.PostMessageW(h,0x1f,0,0)  # WM_CANCELMODE
            print("PASS: native four-item object filter opens on the split arrow")
    except Exception:
        # The screenshot after a layout failure is more valuable than an
        # empty artifact. Do not hide the original assertion if capture fails.
        try:
            if proc.poll() is None:
                capture(frame(u, proc), "ribbon-failure")
        except Exception:
            pass
        raise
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
        plan = Path("Site-plan.pdf").resolve()
        run(api(), plan if plan.exists() else pdf, root / "profile")
    print("PASS: native grouped ribbon, mode transitions, home shortcuts and narrow-window accessibility")
