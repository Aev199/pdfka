"""Windows A/B test for the pinned PDFka build. Uses the upstream test interface."""
import argparse
import ctypes as C
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import re
import statistics
import struct
import subprocess
import tempfile
import threading
import time
import uuid

import terrain

# Command IDs from pinned src/shared/{Commands,SumatraControlCommon}.h
IDLE, SCROLL = 54, 144
ZOOMS = {100:286, 200:283, 400:282, 800:281}
VP = (800, 480)


def exact(pipe, n):
    data = bytearray()
    while len(data) < n:
        b = pipe.read(n-len(data))
        if not b:
            raise EOFError('Viewer stopped responding')
        data.extend(b)
    return data


def request(pipe, cmd, values=None):
    # Little-endian command and sequence number, then typed arguments.
    args = struct.pack('<Hi', 1, 30000) if cmd == IDLE else b''
    if values is not None:
        args = b''
        for value in values:
            if isinstance(value, str):
                b = value.encode('utf-8')
                args += struct.pack('<HI', 3, len(b)) + b + b'\0'
            else:
                args += struct.pack('<Hi', 1, value)
    body = struct.pack('<HH', cmd, 1) + args + b'\0\0'
    pipe.write(struct.pack('<I',len(body)) + body)
    size, = struct.unpack('<I',exact(pipe,4))
    if not 17 <= size <= 65536:
        raise ValueError(f'Bad response length {size}')
    b = exact(pipe,size)
    seq, kind, rc, string, n = struct.unpack_from('<HHiHI',b)
    if (seq,kind,string)!=(1,1,3) or size!=n+17:
        raise ValueError(f'Unexpected control response {b[:32]!r}')
    result = b[14:14+n].decode('utf8').strip()
    if rc:
        raise RuntimeError(result)
    return result


def state(s):
    m = re.search(r'zoomV=([\d.]+).*?vp=(\d+)x(\d+) ready=1',s)
    if not m:
        raise ValueError(s)
    return round(float(m[1]),1), (int(m[2]),int(m[3]))


def connect(proc, name):
    deadline = time.monotonic()+30
    while time.monotonic()<deadline and proc.poll() is None:
        try:
            return open('\\\\.\\pipe\\'+name, 'r+b', buffering=0)
        except OSError as e:
            # Python FileIO maps the CRT's ENOENT to FileNotFoundError
            # without setting winerror when the server is still starting.
            if not isinstance(e, FileNotFoundError) and getattr(e, 'winerror', None) not in (2, 231):
                raise
            time.sleep(.005)
    raise TimeoutError(f'No test connection, exit={proc.poll()}')


class Memory(C.Structure):
    _fields_ = [('cb',W.DWORD),('faults',W.DWORD)]+[(k,C.c_size_t) for k in
        'peak rss peakPaged paged peakNonPaged nonPaged pagefile peakPagefile private'.split()]


def memory(proc):
    m = Memory()
    m.cb = C.sizeof(m)
    if not C.windll.psapi.GetProcessMemoryInfo(W.HANDLE(int(proc._handle)),C.byref(m),m.cb):
        raise C.WinError()
    return {k+'_mib':round(getattr(m,k)/1048576,2) for k in ('private','rss','peak')}


def api():
    u = C.windll.user32
    u.SetProcessDPIAware()
    for fn, rt, args in [
        (u.FindWindowExW,W.HWND,[W.HWND,W.HWND,W.LPCWSTR,W.LPCWSTR]),
        (u.GetWindowThreadProcessId,W.DWORD,[W.HWND,C.POINTER(W.DWORD)]),
        (u.GetWindowRect,W.BOOL,[W.HWND,C.POINTER(W.RECT)]),
        (u.SetWindowPos,W.BOOL,[W.HWND,W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT]),
        (u.SendMessageW,C.c_ssize_t,[W.HWND,W.UINT,W.WPARAM,W.LPARAM]),
    ]:
        fn.restype,fn.argtypes = rt,args
    return u


def frame(u,proc):
    h = None
    pid = W.DWORD()
    while True:
        h = u.FindWindowExW(None,h,None,None)
        if not h:
            raise RuntimeError('Missing viewer window')
        u.GetWindowThreadProcessId(h,C.byref(pid))
        if pid.value==proc.pid and u.FindWindowExW(h,None,'SUMATRA_PDF_CANVAS',None):
            return h


def fit_viewport(u,h,pipe,vp):
    r = W.RECT()
    for _ in range(5):
        if vp == VP:
            return
        if not u.GetWindowRect(h,C.byref(r)):
            raise C.WinError()
        width = r.right-r.left+VP[0]-vp[0]
        height = r.bottom-r.top+VP[1]-vp[1]
        if not u.SetWindowPos(h,None,0,0,width,height,4):
            raise C.WinError()
        time.sleep(.15)
        _,vp = state(request(pipe,IDLE))
    if vp!=VP:
        raise RuntimeError(f'Viewport {vp} instead of {VP}')


def elapsed(start):
    return round((time.perf_counter()-start)*1000,2)


def run(u,exe,pdf,profile,mode,iteration):
    name = 'pdfka-'+uuid.uuid4().hex
    env = dict(os.environ,SUMATRA_WORKSPACE_PROTOTYPE=str(int(mode=='PDFka')))
    start = time.perf_counter()
    proc = subprocess.Popen([str(exe),'-for-testing','-lang','ru','-appdata',str(profile),
                            '-dbg-control',name,'-zoom','100',str(pdf)],env=env)
    timer = threading.Timer(155,proc.kill)
    timer.daemon = True
    timer.start()
    try:
        with connect(proc,name) as pipe:
            first = request(pipe,IDLE)
            ms = elapsed(start)
            z,vp = state(first)
            h = frame(u,proc)
            if bool(u.FindWindowExW(h,None,'PDFKA_WORKSPACE',None)) != (mode=='PDFka'):
                raise RuntimeError('Unexpected UI variant')
            row = dict(mode=mode,iteration=iteration,start_ms=ms,initial_vp=vp,initial_zoom=z,steps=[])
            # Startup uses the real initial layout. All other operations have equal viewports.
            fit_viewport(u,h,pipe,vp)
            if z!=100:
                raise RuntimeError(f'Initial zoom {z}')
            row['base'] = memory(proc)

            def step(label,cmd,zoom):
                t = time.perf_counter()
                u.SendMessageW(h,0x111,cmd,0)
                command = elapsed(t)
                idle = request(pipe,IDLE)
                total = elapsed(t)
                if state(idle)!=(zoom,VP):
                    raise RuntimeError(f'{label}: {idle}')
                position = request(pipe,SCROLL)
                row['steps'].append(dict(action=label,command_ms=command,ready_ms=total,
                                        position=position,**memory(proc)))
            for zoom in (200,400,800):
                step('zoom'+str(zoom),ZOOMS[zoom],zoom)
            for i in range(4):
                step('right'+str(i+1),254,800)
            for i in range(4):
                step('left'+str(i+1),253,800)
            for zoom in (400,200,100):
                step('return'+str(zoom),ZOOMS[zoom],zoom)
            if mode == 'PDFka' and iteration == 1:
                # Separate measurement sample after the normal A/B metrics.
                # Query the same native snap function as a canvas click, via
                # the test interface, so the initial cost includes PDF path extraction.
                u.SendMessageW(h,0x111,560,0)
                request(pipe,IDLE)
                t=time.perf_counter()
                snap=request(pipe,159,['snapquery',1,100,100])
                first_ms=elapsed(t)
                m=re.search(r'primitives=(\d+) nodes=(\d+)',snap)
                if not m:
                    raise RuntimeError('Missing snap index state: '+snap)
                warm=[]
                for i in range(64):
                    t=time.perf_counter()
                    result=request(pipe,159,['snapquery',1,100+i*9,100+i*7])
                    warm.append(elapsed(t))
                    if f'primitives={m[1]} nodes={m[2]}' not in result:
                        raise RuntimeError('Snap index changed on same sheet: '+result)
                row['snap']=dict(primitives=int(m[1]),nodes=int(m[2]),first_ms=first_ms,
                                 warm_median_ms=round(statistics.median(warm),2),warm_max_ms=max(warm),
                                 memory=memory(proc))
            return row
    finally:
        try:
            if proc.poll() is None:
                try:
                    u.SendMessageW(frame(u,proc),0x10,0,0)
                    proc.wait(4)
                except (RuntimeError,subprocess.TimeoutExpired):
                    proc.kill()
            proc.wait()
        finally:
            timer.cancel()


def summary(rows):
    def median(values):
        return round(statistics.median(values),2)
    result = {}
    for mode in ('Classic','PDFka'):
        subset = [row for row in rows if row['mode']==mode]
        if not subset:
            continue
        result[mode] = dict(start_ms=median(r['start_ms'] for r in subset),
                            peak_rss_mib=median(r['steps'][-1]['peak_mib'] for r in subset),
                            private_end_mib=median(r['steps'][-1]['private_mib'] for r in subset))
        for op in ['zoom200','zoom400','zoom800','right','left','return']:
            result[mode][op+'_ms'] = median(s['ready_ms'] for r in subset for s in r['steps']
                                             if s['action'].startswith(op))
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--exe',type=Path,default=Path('dist/SumatraPDF.exe'))
    ap.add_argument('--pdf',type=Path)
    ap.add_argument('--output',type=Path,default=Path('performance.json'))
    ap.add_argument('--pairs',type=int,default=4,choices=range(1,13))
    args = ap.parse_args()
    u = api()
    rows = []
    report = dict(commit=os.getenv('GITHUB_SHA'),vp=VP,runs=rows)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        pdf = args.pdf.resolve() if args.pdf else Path(d)/'Terrain.pdf'
        if not args.pdf:
            report['synthetic'] = terrain.build(pdf)
        if not pdf.is_file() or not args.exe.is_file():
            raise FileNotFoundError('PDF or SumatraPDF.exe not found')
        for i in range(args.pairs):
            for mode in (('Classic','PDFka') if i%2==0 else ('PDFka','Classic')):
                with tempfile.TemporaryDirectory(dir=d,ignore_cleanup_errors=True) as profile:
                    row = run(u,args.exe.resolve(),pdf,profile,mode,i+1)
                print(mode,i+1,row['start_ms'],row['initial_vp'],flush=True)
                rows.append(row)
                report['summary'] = summary(rows)
                args.output.write_text(json.dumps(report,indent=2),encoding='utf8')
    print(json.dumps(report['summary'],indent=2))
    if not args.pdf:
        snap=next(r['snap'] for r in rows if 'snap' in r)
        if snap['primitives'] < 10000 or snap['nodes'] == 0:
            raise RuntimeError('Heavy vector snap index did not build: '+str(snap))
        print('Heavy drawing snap:',json.dumps(snap))
        for pair in range(0,len(rows),2):
            for r in rows[pair:pair+2]:
                if len({s['position'] for s in r['steps'][2:7]})!=5:
                    raise RuntimeError('Page movement did not visit five distinct positions')
            for a,b in zip(rows[pair]['steps'],rows[pair+1]['steps']):
                if a['position']!=b['position']:
                    print('Check view origins',a['action'],a['position'],b['position'])


if __name__ == '__main__':
    main()
