"""Windows smoke test for PDFka's native page-content mode and round-trip."""
import os
import shutil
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

def fixture(path, stroke=False, group=False, both=False, overlap=False, filters=False):
    stream = b"BT /F1 18 Tf 72 700 Td (Original text) Tj ET\nBT /F1 18 Tf 72 650 Td (Keep this line) Tj ET\n0.2 0.4 0.8 rg 72 400 150 70 re f\n"
    if stroke:
        stream = stream.replace(b"0.2 0.4 0.8 rg", b"0.2 0.4 0.8 RG 1 w").replace(b"re f", b"re S")
    if group:
        stream += b"0.8 0.2 0.1 rg 300 400 80 55 re f\n"
    if both:
        stream = stream.replace(b"re f", b"re 3 w h 0.7 0.1 0.2 RG B")
    if overlap:
        stream += (b"0.8 0.2 0.1 rg 72 400 150 70 re f\n"
                   b"0.1 0.8 0.2 rg 110 420 40 25 re f\n")
    if filters:
        stream = (b"0.2 0.4 0.8 rg 72 400 150 70 re f\n"
                  b"q 150 0 0 70 72 400 cm /Im1 Do Q\n"
                  b"BT /F1 18 Tf 90 425 Td (Original text) Tj ET\n")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    ]
    if filters:
        objects[2] = objects[2].replace(b"/Font <<", b"/XObject << /Im1 6 0 R >> /Font <<")
        objects.append(b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 "
                       b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length 3 >>\n"
                       b"stream\n\x80\xa0\xc0\nendstream")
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

def check_plan(ce, items, invoke, idle, h, original):
    # Site-plan.pdf has a rotated local coordinate system and clipped paths.
    assert len(original) > 200, len(original)
    label, = [e for e in original if e[4] == "B-106"]
    def is_marker(e):
        x,y,w,height = e[2]
        return (e[1] == "path" and 18 < w < 35 and 18 < height < 35
                and abs(x+w/2-548.81)<1 and abs(y+height/2-538.68)<1)
    marker, = [e for e in original if is_marker(e)]
    def select(e, name):
        assert ce("select",1,e[0]).startswith("OK")
        idle()
        capture(h, name)

    invoke("CmdToggleEditContent")
    select(label, "plan-label-before")
    assert ce("settext",1,label[0],"B-109").startswith("OK")
    edited = items()
    updated, = [e for e in edited if e[0] == label[0]]
    assert updated[4] == "B-109" and updated[3] == label[3], updated
    assert all(abs(a-b)<0.2 for a,b in zip(updated[2],label[2])), (label,updated)
    assert edited == [updated if e == label else e for e in original]
    select(marker, "plan-marker-before")
    assert ce("move",1,marker[0],0,12).startswith("OK")
    moved = items()
    shifted, = [e for e in moved if e[0] == marker[0]]
    x,y,w,height = marker[2]
    assert all(abs(a-b)<0.1 for a,b in zip(shifted[2],(x,y+12,w,height))), (marker,shifted)
    assert moved == [shifted if e == marker else e for e in edited]
    invoke("CmdUndo")
    assert items() == edited
    invoke("CmdRedo")
    assert items() == moved
    select(shifted, "plan-marker-after")
    invoke("CmdToggleEditContent")
    invoke("CmdSaveAnnotations")
    return moved


def run(u, pdf, profile, reopened=None, *, plan=False, stroke=False, group=False, both=False, overlap=False, engineering=False, filters=False):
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
            rc = W.RECT()
            ribbon = u.FindWindowExW(h,None,"PDFKA_WORKSPACE",None)
            assert ribbon
            def press(control,button):
                dump = request(pipe,74,["ribbon",0,0])
                match = re.search(rf"{control}={button} rect=(\d+,\d+,\d+,\d+)",dump)
                assert match, dump
                x,y,w,height = map(int,match[1].split(","))
                assert w>0 and height>0
                x += w//2
                y += height//2
                assert u.GetWindowRect(ribbon,C.byref(rc))
                u.SetCursorPos(rc.left+x,rc.top+y)
                for msg,wp in [(0x200,0),(0x201,1),(0x202,0)]:
                    u.SendMessageW(ribbon,msg,wp,(y<<16)|x)
                idle()

            def paint_state():
                dump = request(pipe,74,["ribbon",0,0])
                m = re.search(r"paint=(-?\d+) width=(-?[\d.]+)", dump)
                assert m, dump
                return int(m[1]), float(m[2])

            if filters:
                kinds = {e[1]: e[0] for e in original}
                assert set(kinds) == {"text", "image", "path"} and len(original) == 3, original

                def filter_state(index):
                    dump = request(pipe, 74, ["ribbon", 0, 0])
                    assert re.search(rf"\bfilter={index}\b", dump), dump

                def select_filter(index):
                    assert request(pipe, 74, ["filter", index, 0]) == "OK"
                    idle()
                    filter_state(index)
                    assert "on=1" in ce("state")

                select_filter(1)
                capture(h, "content-filter-home")
                assert ce("select", 1, kinds["text"]).startswith("OK")
                idle()
                x,y,w,height = map(int, ce("selrect").split()[1:])
                x += w//2
                y += height//2
                assert u.GetWindowRect(canvas, C.byref(rc))
                u.SetCursorPos(rc.left+x, rc.top+y)
                lp = (y<<16)|x

                def click_kind(kind):
                    for msg,wp in [(0x200,0),(0x201,1),(0x202,0)]:
                        u.SendMessageW(canvas,msg,wp,lp)
                    idle()
                    state = ce("state")
                    assert re.search(rf"\bsel=1:{kinds[kind]}\b", state), state

                click_kind("text")
                dump = request(pipe, 74, ["ribbon", 0, 0])
                assert "active=6" in dump, dump
                capture(h, "content-filter")
                for index, kind in [(2,"image"),(3,"path"),(0,"text")]:
                    select_filter(index)
                    assert "sel=0:-1" in ce("state"), ce("state")
                    click_kind(kind)
                invoke("CmdToggleEditContent")
                assert "on=0" in ce("state")
                filter_state(0)
                return

            if overlap:
                paths = [e for e in original if e[1] == "path"]
                assert len(paths) == 3, original
                assert paths[0][2] == paths[1][2], paths
                invoke("CmdToggleEditContent")
                # Obtain the screen position of the smaller path before clicking.
                assert ce("select", 1, paths[2][0]).startswith("OK")
                idle()
                x, y, w, height = map(int, ce("selrect").split()[1:])
                x += w // 2
                y += height // 2
                rc = W.RECT()
                assert u.GetWindowRect(canvas, C.byref(rc))
                u.SetCursorPos(rc.left + x, rc.top + y)
                lp = (y << 16) | x

                def click(shift=False):
                    flags = 4 if shift else 0  # MK_SHIFT
                    for msg, wp in [(0x200, flags), (0x201, flags | 1), (0x202, flags)]:
                        u.SendMessageW(canvas, msg, wp, lp)
                    idle()

                def selected(index):
                    state = ce("state")
                    assert re.search(rf"\bsel=1:{index}\b", state), state

                click()
                selected(paths[2][0])
                click(True)
                selected(paths[0][0])
                dump = request(pipe, 74, ["ribbon", 0, 0])
                assert "overlap=2/3" in dump, dump
                capture(h, "content-overlap")
                click(True)
                selected(paths[1][0])
                click(True)
                selected(paths[2][0])
                click(True)
                selected(paths[0][0])
                # Queue the key after the clicks and wait for the viewer to settle.
                u.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
                u.PostMessageW.restype = W.BOOL
                assert u.PostMessageW(canvas, 0x100, 0x27, 0)
                time.sleep(.4)
                idle()
                moved = items()
                first = paths[0]
                updated, = [e for e in moved if e[0] == first[0]]
                expected = (first[2][0] + 1, *first[2][1:])
                assert all(abs(a-b) < .1 for a, b in zip(updated[2], expected)), (first, updated)
                assert moved == [updated if e == first else e for e in original], moved
                def history(index):
                    dump = request(pipe, 74, ["ribbon", 0, 0])
                    m = re.search(rf"quick={index} enabled=1 rect=(\d+),(\d+),(\d+),(\d+)", dump)
                    assert m, dump
                    x,y,w,dy = map(int,m.groups())
                    px,py = x+w//2,y+dy//2
                    assert u.GetWindowRect(ribbon,C.byref(rc))
                    u.SetCursorPos(rc.left+px,rc.top+py)
                    for msg,wp in [(0x200,0),(0x201,1),(0x202,0)]:
                        u.SendMessageW(ribbon,msg,wp,(py<<16)|px)
                    time.sleep(.35)
                    idle()
                history(1)
                assert items() == original
                history(2)
                assert items() == moved
                history(1)
                assert items() == original
                return

            if engineering:
                # Mixed scripts and real Unicode math, including U+2205, not the letter Ø.
                labels = ["∅16 А500С", "σ ≤ 120 кПа"]
                def check_labels(rows):
                    actual = [e[4].replace("\u00a0", " ") for e in rows if e[1] == "text"]
                    assert actual == labels, rows
                if reopened is not None:
                    assert original == reopened, (original, reopened)
                    check_labels(original)
                    assert "OK match=120" in request(pipe, 18, ["120", "120"])
                    capture(h, "content-engineering-reopened")
                    return
                invoke("CmdToggleEditContent")
                for i, label in enumerate(labels):
                    assert ce("settext", 1, i, label).startswith("OK")
                    idle()
                changed = items()
                check_labels(changed)
                assert original[2] == changed[2]
                invoke("CmdUndo")
                assert items()[1] == original[1]
                invoke("CmdRedo")
                assert items() == changed
                assert ce("select", 1, 1).startswith("OK")
                idle()
                capture(h, "content-engineering")
                invoke("CmdToggleEditContent")
                invoke("CmdSaveAnnotations")
                return changed

            if group:
                paths = [e for e in original if e[1] == "path"]
                assert len(paths) == (4 if reopened is not None else 2), original
                invoke("CmdToggleEditContent")
                if reopened is not None:
                    assert original == reopened, (original, reopened)
                    capture(h, "content-group-reopened")
                    return

                def selection_center(index):
                    assert ce("select", 1, index).startswith("OK")
                    idle()
                    x,y,w,height = map(int, ce("selrect").split()[1:])
                    return x+w//2, y+height//2

                second = selection_center(paths[1][0])
                selection_center(paths[0][0])
                assert u.GetWindowRect(canvas,C.byref(rc))
                x,y = second
                u.SetCursorPos(rc.left+x,rc.top+y)
                lp = (y<<16)|x
                for msg,wp in [(0x200,0x0008),(0x201,0x0009),(0x202,0x0008)]:
                    u.SendMessageW(canvas,msg,wp,lp)
                idle()
                capture(h, "content-group")
                press("property",4)
                duplicated = items()
                assert len(duplicated) == len(original)+2, duplicated
                # The editor must automatically select both copies.
                copy_ids = [path[0]+i+1 for i,path in enumerate(paths)]
                copies = [next(e for e in duplicated if e[0]==index) for index in copy_ids]
                for source, copy in zip(paths,copies):
                    assert copy[1]==source[1] and abs(copy[2][0]-source[2][0]-12)<.1, (source,copy)
                    assert abs(abs(copy[2][1]-source[2][1])-12)<.1, (source,copy)
                capture(h, "content-group-copied")
                u.PostMessageW.argtypes = [W.HWND,W.UINT,W.WPARAM,W.LPARAM]
                u.PostMessageW.restype = W.BOOL
                assert u.PostMessageW(canvas,0x100,0x27,0)
                time.sleep(.4)
                idle()
                moved = items()
                for copy in copies:
                    updated = next(e for e in moved if e[0]==copy[0])
                    assert abs(updated[2][0]-copy[2][0]-1)<.1, (copy,updated)
                assert u.PostMessageW(canvas,0x100,0x2E,0)
                time.sleep(.4)
                idle()
                deleted = items()
                assert deleted==original, (deleted,original)
                invoke("CmdUndo")
                assert items()==moved
                invoke("CmdRedo")
                assert items()==deleted
                invoke("CmdUndo")
                assert items()==moved
                invoke("CmdToggleEditContent")
                invoke("CmdSaveAnnotations")
                return moved

            if both:
                shape = next(e for e in original if e[1]=="path")
                invoke("CmdToggleEditContent")
                def select_both():
                    assert ce("select",1,shape[0]).startswith("OK")
                    idle()
                    dump = request(pipe,74,["ribbon",0,0])
                    m = re.search(r"paint=(-?\d+) width=([\d.]+).*?fill=(-?\d+)",dump,re.S)
                    assert m, dump
                    return int(m[1]),float(m[2]),int(m[3])
                initial = select_both()
                if reopened is not None:
                    assert (original,initial)==reopened, (original,initial,reopened)
                    capture(h,"content-both-reopened")
                    return
                def choose_color(button):
                    press("property",button)
                    dump = request(pipe,74,["ribbon",0,0])
                    swatches = list(re.finditer(r"[=;][^:;\n]+:(-?\d+),(-?\d+),(\d+),(\d+):0",dump))
                    assert swatches, dump
                    swatch = swatches[0 if button == 1 else min(3,len(swatches)-1)]
                    popup = u.FindWindowExW(None,None,"SumatraAnnotColorPopup",None)
                    assert popup and swatch, dump
                    assert u.GetWindowRect(popup,C.byref(rc))
                    x,y,w,dy = map(int,swatch.groups())
                    x += w//2
                    y += dy//2
                    u.SetCursorPos(x,y)
                    for msg,wp in [(0x200,0),(0x201,1),(0x202,0)]:
                        u.SendMessageW(popup,msg,wp,((y-rc.top)<<16)|(x-rc.left))
                    time.sleep(.3)
                    idle()
                choose_color(1)
                stroke_changed = select_both()
                assert stroke_changed[0]!=initial[0] and stroke_changed[1:]==initial[1:], (initial,stroke_changed)
                choose_color(3)
                styled = select_both()
                assert styled[0:2]==stroke_changed[0:2] and styled[2]!=stroke_changed[2], (stroke_changed,styled)
                invoke("CmdUndo")
                assert select_both()==stroke_changed
                invoke("CmdRedo")
                assert select_both()==styled
                after = items()
                capture(h,"content-both-styled")
                invoke("CmdToggleEditContent")
                invoke("CmdSaveAnnotations")
                return after,styled

            if stroke:
                shape = next(e for e in original if e[1] == "path")
                invoke("CmdToggleEditContent")
                def select_path():
                    ce("select",1,shape[0])
                    idle()
                    return paint_state()
                initial = select_path()
                if reopened is not None:
                    assert (original, initial) == reopened, (original, initial, reopened)
                    capture(h,"content-style-reopened")
                    return
                assert initial[1] == 1 and initial[0] >= 0, initial
                request(pipe,181,["2,5"])
                press("property",2)
                assert select_path() == (initial[0],2.5)
                invoke("CmdUndo")
                assert select_path() == initial
                invoke("CmdRedo")
                assert select_path() == (initial[0],2.5)
                press("property",1)
                dump = request(pipe,74,["ribbon",0,0])
                swatch = re.search(r"[=;][^:;\n]+:(-?\d+),(-?\d+),(\d+),(\d+):0",dump)
                popup = u.FindWindowExW(None,None,"SumatraAnnotColorPopup",None)
                assert popup and swatch, dump
                assert u.GetWindowRect(popup,C.byref(rc))
                x,y,w,dy = map(int,swatch.groups())
                x += w//2
                y += dy//2
                u.SetCursorPos(x,y)
                for msg,wp in [(0x200,0),(0x201,1),(0x202,0)]:
                    u.SendMessageW(popup,msg,wp,((y-rc.top)<<16)|(x-rc.left))
                time.sleep(.3)
                idle()
                styled = select_path()
                assert styled[0] >= 0 and styled[0] != initial[0] and styled[1] == 2.5, (initial,styled,dump)
                after = items()
                assert [e for e in original if e[1]=="text"] == [e for e in after if e[1]=="text"]
                capture(h,"content-style")
                invoke("CmdToggleEditContent")
                invoke("CmdSaveAnnotations")
                return after, styled

            if reopened is not None:
                assert original == reopened, (original, reopened)
                capture(h, "plan-reopened" if plan else "content-reopened")
                if not plan:
                    assert "OK match=Проверено" in request(pipe, 18, ["Проверено", "проверено"])
                    if os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted":
                        # Use the isolated Windows runner's clipboard only.
                        invoke("CmdSelectAll")
                        invoke("CmdCopySelection")
                        copied = subprocess.check_output(
                            ["powershell", "-NoProfile", "-Command",
                             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"],
                            timeout=15).decode("utf-8-sig").replace("\u00a0", " ")
                        assert NEW in copied and "Keep this line" in copied and "Original text" not in copied
                        print("PASS: search and Windows clipboard after reopen")
                return

            if plan:
                return check_plan(ce, items, invoke, idle, h, original)
            assert len(original) == 3, original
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
            dump = request(pipe,74,["ribbon",0,0])
            assert int(re.search(r"textNotice=(\d+)",dump)[1]) & 1, dump
            capture(h, "content-font-substitution")
            # MuPDF may extract a visible inter-word space in a fallback font
            # as U+00A0. Check exact wording, preserve the raw extracted text
            # for undo/redo and reopen comparisons below.
            assert any(e[4].replace("\u00a0", " ") == NEW for e in changed) and not any(e[4] == text[4] for e in changed), changed
            assert neighbor in changed and shape in changed, changed

            def resize_text(button, before, delta):
                line = next(e for e in before if e[1]=="text" and e!=neighbor)
                ce("select",1,line[0])
                idle()
                press("sizebutton",button)
                after = items()
                updated = next(e for e in after if e[4]==line[4])
                assert abs(float(updated[3])-float(line[3])-delta)<0.05, (line,updated)
                assert after == [updated if e==line else e for e in before], after
                return after

            def check_format_layout(is_text):
                # Revisit both ribbons while the same object remains selected.
                for _ in range(2):
                    dump = request(pipe,74,["ribbon",0,0])
                    assert "active=6" in dump, dump
                    assert not re.search(r"^(?:action|group)=",dump,re.M), dump
                    sizes = re.findall(r"^sizebutton=(\d+) rect=(-?\d+),(-?\d+),(\d+),(\d+)",dump,re.M)
                    rotates = re.findall(r"^rotate=(\d+) rect=(-?\d+),(-?\d+),(\d+),(\d+)",dump,re.M)
                    assert {int(m[0]) for m in sizes} == ({0,1} if is_text else set()), dump
                    assert {int(m[0]) for m in rotates} == {0,1}, dump
                    props = re.findall(r"^property=(\d+) rect=(-?\d+),(-?\d+),(\d+),(\d+)",dump,re.M)
                    assert {int(m[0]) for m in props} == ({0,4,5} if is_text else {3,4,5}), dump
                    rects = [tuple(map(int,m[1:])) for m in sizes+rotates+props]
                    for i,(x,y,w,hgt) in enumerate(rects):
                        assert w>0 and hgt>0, dump
                        for bx,by,bw,bh in rects[i+1:]:
                            assert x+w<=bx or bx+bw<=x or y+hgt<=by or by+bh<=y, dump
                    press("tab",0)
                    home = request(pipe,74,["ribbon",0,0])
                    assert "active=0" in home and "action=" in home and "group=" in home, home
                    assert not re.search(r"^(?:sizebutton|rotate|property)=",home,re.M), home
                    press("tab",6)

            ce("select",1,text[0])
            idle()
            check_format_layout(True)
            request(pipe,181,["21,5"])
            press("property",0)
            precise = items()
            before_line = next(e for e in changed if e[1]=="text" and e!=neighbor)
            after_line = next(e for e in precise if e[1]=="text" and e!=neighbor)
            assert abs(float(after_line[3])-21.5)<.05, precise
            # The fixture starts at (72, 792-700). The ink box includes a
            # one-point fringe on each side, so compare centres, not edges.
            for axis,origin in enumerate((72,92)):
                def center(line):
                    return line[2][axis]+line[2][axis+2]/2
                scale = float(after_line[3])/float(before_line[3])
                expected = origin+(center(before_line)-origin)*scale
                assert abs(center(after_line)-expected)<.05,(axis,before_line,after_line,expected)
            assert neighbor in precise and shape in precise
            capture(h,"content-size-precise")
            invoke("CmdUndo")
            assert items()==changed

            enlarged = resize_text(1,changed,1)
            capture(h,"content-size-increased")
            resize_text(0,enlarged,-1)
            invoke("CmdUndo")
            assert items()==enlarged
            invoke("CmdUndo")
            assert items()==changed
            invoke("CmdRedo")
            assert items()==enlarged
            changed = enlarged
            ce("select",1,shape[0])
            idle()
            assert "sizebutton=" not in request(pipe,74,["ribbon",0,0])
            check_format_layout(False)
            capture(h, "content-vector-selected")
            press("tab",0)
            assert "active=0" in request(pipe,74,["ribbon",0,0])
            press("tab",6)
            press("rotate",1)
            rotated = items()
            obj = next(e for e in rotated if e[1]=="path")
            x0,y0,w0,h0 = shape[2]
            expected_box = (x0+(w0-h0)/2,y0+(h0-w0)/2,h0,w0)
            assert all(abs(a-b)<0.1 for a,b in zip(obj[2],expected_box)), obj
            assert rotated == [obj if e==shape else e for e in changed]
            capture(h,"content-rotated")
            invoke("CmdUndo")
            assert items()==changed
            ce("select",1,shape[0])
            idle()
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
            assert "tab=6 " not in request(pipe,74,["ribbon",0,0])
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

class GUIThreadInfo(C.Structure):
    _fields_ = [("cbSize", W.DWORD), ("flags", W.DWORD)] + [
        (name, W.HWND) for name in ("hwndActive", "hwndFocus", "hwndCapture",
                                    "hwndMenuOwner", "hwndMoveSize", "hwndCaret")
    ] + [("rcCaret", W.RECT)]


def check_edit_tab_switch(u, first, second, profile):
    profile.mkdir()
    name = "pdfka-content-tabs-" + uuid.uuid4().hex
    proc = subprocess.Popen([str(EXE), "-for-testing", "-lang", "ru", "-appdata", str(profile),
                             "-dbg-control", name, "-view", "single page", "-zoom", "fitpage",
                             str(first), str(second)],
                            env=dict(os.environ, SUMATRA_WORKSPACE_PROTOTYPE="1"))
    timer = threading.Timer(90, proc.kill)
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

            def contents():
                return ce("list", 1)

            def current():
                return request(pipe, 88)

            def wait_until(check):
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    if check():
                        return
                    time.sleep(.05)
                raise AssertionError("Timed out waiting for viewer state")

            idle()
            h = frame(u, proc)
            u.SendMessageW(h, 0x112, 0xF030, 0)
            idle()
            # The Home tab, if present, precedes both command-line documents.
            tabs = request(pipe, 164, [-1])
            count = int(re.search(r"count=(\d+)", tabs)[1])
            assert count in (2, 3), tabs
            request(pipe, 164, [count - 2])
            idle()
            wait_until(lambda: first.name.lower() in current().lower())
            original = contents()
            line, = [int(m[1]) for m in (LINE.fullmatch(s) for s in original.splitlines()[1:])
                     if m and m[6] == "Original text"]
            invoke("CmdToggleEditContent")
            wait_until(lambda: "on=1" in ce("state"))
            canvas = u.FindWindowExW(h, None, "SUMATRA_PDF_CANVAS", None)
            assert canvas

            def start_edit():
                assert ce("select", 1, line).startswith("OK")
                idle()
                x,y,w,height = map(int, ce("selrect").split()[1:])
                x += w//2
                y += height//2
                rc = W.RECT()
                assert u.GetWindowRect(canvas, C.byref(rc))
                u.SetCursorPos(rc.left+x,rc.top+y)
                lp = (y<<16)|x
                for msg,wp in [(0x200,0),(0x201,1),(0x202,0),(0x203,1),(0x202,0)]:
                    u.SendMessageW(canvas,msg,wp,lp)
                idle()
                assert "editing=1" in ce("state")
                edit = find_editor(u, canvas, "Original text")
                assert edit
                return edit

            def focus():
                tid = u.GetWindowThreadProcessId(h, None)
                info = GUIThreadInfo()
                info.cbSize = C.sizeof(info)
                u.GetGUIThreadInfo.argtypes = [W.DWORD, C.POINTER(GUIThreadInfo)]
                assert u.GetGUIThreadInfo(tid, C.byref(info))
                return info.hwndFocus

            edit = start_edit()
            assert focus() == edit, focus()
            value = C.create_unicode_buffer("Discard this")
            u.SendMessageW(edit, 0x000C, 0, C.addressof(value))
            u.SendMessageW(edit, 0x0100, 27, 0)
            idle()
            assert "editing=0" in ce("state")
            assert focus() in (h, canvas), focus()
            assert contents() == original

            edit = start_edit()
            value = C.create_unicode_buffer("Committed on tab switch")
            u.SendMessageW(edit, 0x000C, 0, C.addressof(value))
            invoke("CmdNextTab")
            wait_until(lambda: second.name.lower() in current().lower())
            assert second.name.lower() in current().lower(), current()
            assert "editing=1" not in ce("state")
            idle()
            other = contents()
            assert "Committed on tab switch" not in other
            assert "Original text" in other
            invoke("CmdPrevTab")
            wait_until(lambda: first.name.lower() in current().lower())
            assert first.name.lower() in current().lower(), current()
            idle()
            changed = contents()
            assert "Committed on tab switch" in changed and "Original text" not in changed, changed
            invoke("CmdUndo")
            wait_until(lambda: contents() == original)
            assert contents() == original

            # If the save prompt cannot open, the tab must retain its edited line.
            invoke("CmdToggleEditContent")
            wait_until(lambda: "on=1" in ce("state"))
            edit = start_edit()
            value = C.create_unicode_buffer("Pending at close")
            assert u.SendMessageW(edit, 0x000C, 0, C.addressof(value))
            request(pipe, 177)  # TestFailSavePrompt
            invoke("CmdClose")
            wait_until(lambda: "Pending at close" in contents())
            assert first.name.lower() in current().lower(), current()
            assert "modified=1" in request(pipe, 74)
            assert "editing=0" in ce("state")
            print("PASS: Esc, focus, tab switch, undo and unsaved close")
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=5)


def upstream_release_tests(root):
    """Exercise the pinned source's standalone tests against the same Release build."""
    source = Path(__file__).resolve().parents[1] / "upstream"
    tests = source / "tests"
    # The upstream close-tab test terminates other instances by name. Run it
    # only on an isolated GitHub-hosted Windows worker.
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        return
    for name in ("switch-tab-during-content-edit", "close-tab-during-content-edit", "edit-content"):
        folder = root / name
        folder.mkdir()
        for file in ("SumatraPDF.exe", "libsumatrapdf.dll"):
            shutil.copy2(EXE.parent / file, folder / file)
        env = dict(os.environ, SUMATRA_TEST_EXE=str(folder / "SumatraPDF.exe"),
                   SUMATRA_WORKSPACE_PROTOTYPE="0" if name == "edit-content" else "1")
        script = tests / (name + ".ts")
        adapted = None
        if name == "edit-content":
            # -extract-text is debug-only. Get the reopened page text from
            # the native engine via the Release control channel instead.
            text = script.read_text(encoding="utf-8")
            # The glyph box is rounded to whole display pixels. Its width
            # cannot reliably predict a 60 px drag at fit-page zoom.
            scale = "const zoom = rect[2] / L0[two]!.bbox[2]!;"
            assert text.count(scale) == 1
            text = text.replace(scale, r"""const info = await client.waitForRenderIdle();
            const zoom = Number(/zoomR=([\d.]+)/.exec(info)?.[1]);
            check(zoom > 0, "Missing render scale: " + info);""")
            call = "const txt = extractPageText(saved, 1);"
            assert text.count(call) == 1
            text = text.replace(call, """const txt = await withApp(saved, async ({client}) => {
                const [code,raw] = await client.request(ControlCommand.TestMarkupAnnots, []);
                if (code !== 0) throw new Error("Page text unavailable");
                return String(raw).split("page1text=")[1]?.split("\\n")[0] ?? "";
            });""")
            adapted = tests / ("pdfka-release-" + uuid.uuid4().hex + ".ts")
            adapted.write_text(text, encoding="utf-8")
            script = adapted
        try:
            print("Running upstream", name, flush=True)
            expression = f'import {{testit}} from "./tests/{script.name}"; await testit(); process.exit(0)'
            subprocess.run(["bun", "-e", expression], cwd=source, env=env, check=True, timeout=240)
        finally:
            if adapted:
                adapted.unlink(missing_ok=True)


if __name__ == "__main__":
    SHOTS.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pdfka-content-") as directory:
        root = Path(directory)
        pdf = root/"content.pdf"
        fixture(pdf)
        u = api()
        other_pdf = root/"other.pdf"
        fixture(other_pdf)
        result = run(u,pdf,root/"first")
        run(u,pdf,root/"second",result)
        grouped = root/"group.pdf"
        fixture(grouped, group=True)
        group_result = run(u,grouped,root/"group-first",group=True)
        run(u,grouped,root/"group-second",group_result,group=True)
        both_pdf = root/"both.pdf"
        fixture(both_pdf, both=True)
        both_result = run(u,both_pdf,root/"both-first",both=True)
        run(u,both_pdf,root/"both-second",both_result,both=True)
        stroke = root/"stroke.pdf"
        fixture(stroke, stroke=True)
        styled = run(u,stroke,root/"style-first",stroke=True)
        run(u,stroke,root/"style-second",styled,stroke=True)
        subprocess.run(["node", str(Path(__file__).with_name("plan.cjs").resolve())],
                       cwd=root, check=True)
        drawing = root/"Site-plan.pdf"
        expected = run(u,drawing,root/"plan-first",plan=True)
        run(u,drawing,root/"plan-second",expected,plan=True)
        tab_pdf = root / "tab-edit.pdf"
        fixture(tab_pdf)
        check_edit_tab_switch(u,tab_pdf,other_pdf,root/"tabs")
        overlapping = root / "overlap.pdf"
        fixture(overlapping, overlap=True)
        run(u, overlapping, root / "overlap", overlap=True)
        filtered = root / "filter.pdf"
        fixture(filtered, filters=True)
        run(u, filtered, root / "filter", filters=True)
        engineering = root / "engineering.pdf"
        fixture(engineering)
        labels = run(u, engineering, root / "engineering", engineering=True)
        run(u, engineering, root / "engineering-reopen", labels, engineering=True)
        print("PASS: type filters, overlap cycle, quick undo/redo, isolated nudge and engineering symbols after reopen")
        upstream_release_tests(root)
    print("PASS: rotated site plan label, marker, neighbors and reopen")
    print("PASS: native text retype, Cyrillic, vector move/scale/nudge/delete, undo/redo and saved PDF round-trip")
