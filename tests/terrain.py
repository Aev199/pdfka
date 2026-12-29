"""Generate a deterministic A0-sized vector stress case. No fonts or data files needed."""
import math
import random
import re
import zlib
from pathlib import Path


def build(path):
    seed = random.Random(501)
    ops = []
    put = ops.append

    def label(x, y, text, size=3):
        put(f'BT /F {size} Tf {x} {y} Td ({text}) Tj ET')

    put('q 20 20 3330 2344 re W n .79 .55 .32 RG .19 w')
    # Terrain contours, each segment painted separately like a fragmented CAD export.
    for j in range(432):
        def level(x):
            return round(6*j-90+42*math.sin(x/98+j/29)+27*math.sin(x/47-j/17)+8*math.cos(x/24), 2)
        y = level(0)
        put('.42 w' if j % 5 == 0 else '.16 w')
        for x in range(8, 3377, 8):
            z = level(x)
            put(f'{x-8} {y} m {x} {z} l S')
            y = z
    put('.31 .42 .48 RG .22 w .22 .27 .32 rg')
    for x in range(50, 3370, 100):
        for y in range(50, 2380, 100):
            put(f'{x-4} {y} m {x+4} {y} l S {x} {y-4} m {x} {y+4} l S')
            label(x+6, y+1, f'{x+450000} / {y+240000}', 3.2)
    put('q .9962 .08716 -.08716 .9962 106 -142 cm')
    # Roads, utilities, inspection chambers and elevation marks.
    for rotation, length, rows in [(False, 3800, 14), (True, 2800, 19)]:
        put('q 0 1 -1 0 3370 0 cm' if rotation else 'q')
        for row in range(-1, rows):
            y = 60 + 196*row
            for color, width in [('.19 .24 .26', 37), ('.95 .96 .96', 36), ('.28 .30 .32', 29), ('1 1 1', 28)]:
                put(f'{color} RG {width} w -200 {y} m {length} {y} l S')
            put(f'.23 .27 .31 RG .24 w [5 4] 0 d -200 {y} m {length} {y} l S [] 0 d')
            for offset, color in [(-16, '.08 .38 .76'), (-12, '.82 .15 .12'), (17, '.02 .44 .37')]:
                b = y + offset
                put(f'{color} RG .48 w -200 {b} m {length} {b} l S 1 1 1 rg')
                for x in range(-80, length, 41):
                    put(f'{x} {b-1} 2 2 re B')
                    put('.18 .21 .24 rg')
                    label(x+3, b+1, f'{seed.uniform(127, 132):.2f}', 2.65)
                    put('1 1 1 rg')
        put('Q')
    for i in range(-1,18):
        for j in range(-1,13):
            x, y = 60+196*i, 60+196*j
            put(f'.22 .28 .31 RG .28 w {x+26} {y+26} 144 144 re S')
            for k in range(4):
                u = x+34+72*(k%2)
                v = y+37+72*(k//2)
                w, h = seed.randint(38,55), seed.randint(29,45)
                put(f'.92 .93 .91 rg .18 .21 .24 RG .52 w {u} {v} {w} {h} re B')
                put(f'q {u} {v} {w} {h} re W n .62 .66 .67 RG .14 w')
                for a in range(-h,w,3):
                    put(f'{u+a} {v} m {u+a+h} {v+h} l S')
                put('Q .14 .2 .24 rg')
                label(u+9, v+12, f'B-{(i+1)*56+(j+1)*4+k}', 5.5)
                for a in range(7):
                    tx, ty = u+8*a, v+53
                    put(f'.14 .46 .31 RG .19 w {tx-3} {ty} m {tx} {ty+3} l {tx+3} {ty} l {tx} {ty-3} l h S')
                    put(f'{tx-1} {ty} m {tx+1} {ty} l S')
            put('.13 .21 .3 rg .13 .21 .3 RG .21 w')
            for k in range(13):
                tx, ty = x+seed.randrange(24,154), y+seed.choice([28,98,165])
                put(f'{tx-1} {ty} m {tx+1} {ty} l S')
                label(tx+2, ty, f'{seed.uniform(125, 133):.2f}')
    put('Q Q .1 .18 .22 RG 1 w 20 20 3330 2344 re S 1 1 1 rg 2820 20 530 63 re B .1 .18 .22 rg')
    label(2836, 44, 'PDFka    /    SYNTHETIC VECTOR TEST    /    1:500', 18)
    data = ('\n'.join(ops)+'\n').encode('ascii')
    compressed = zlib.compress(data, 5)
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Count 1 /Kids [3 0 R] >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 3370 2384] /Resources << /Font << /F 5 0 R >> >> /Contents 4 0 R >>',
        b'<< /Filter /FlateDecode /Length %d >>\nstream\n'%len(compressed)+compressed+b'\nendstream',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    with open(path, 'wb') as f:
        f.write(b'%PDF-1.5\n')
        offsets = []
        for n, obj in enumerate(objects,1):
            offsets.append(f.tell())
            f.write(b'%d 0 obj\n'%n+obj+b'\nendobj\n')
        start = f.tell()
        f.write(b'xref\n0 6\n0000000000 65535 f \n')
        for x in offsets:
            f.write(b'%010d 00000 n \n'%x)
        f.write(b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n'%start)
    return dict(bytes=Path(path).stat().st_size, stream_bytes=len(data),
                paths=len(re.findall(rb' [SB](?: |\n)',data)), labels=data.count(b' Tj ET'))


if __name__ == '__main__':
    print(build('Terrain.pdf'))
