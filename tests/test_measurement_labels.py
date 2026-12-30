"""Test the actual native measurement label layout, without a Windows renderer."""
import pathlib
import shutil
import subprocess
import sys
import tempfile

source = pathlib.Path(sys.argv[1]) / "src/MeasurementToolbar.cpp"
text = source.read_text(encoding="utf-8")
layout = text[text.index("struct MeasurementLabelLayout {"):text.index("static void DrawLabel(")]
fixture = r'''
#include <algorithm>
#include <cassert>
struct Rect {
    int x=0,y=0,dx=0,dy=0;
    int Right() const {return x+dx;}
    int Bottom() const {return y+dy;}
    bool IsEmpty() const {return dx<=0||dy<=0;}
    Rect Intersect(Rect o) const {
        int a=std::max(x,o.x), b=std::max(y,o.y);
        return {a,b,std::max(0,std::min(Right(),o.Right())-a),std::max(0,std::min(Bottom(),o.Bottom())-b)};
    }
    void Inflate(int a,int b){x-=a;y-=b;dx+=2*a;dy+=2*b;}
};
''' + layout + r'''
int main() {
    Rect viewport{0,0,700,500};
    MeasurementLabelLayout labels;
    Rect a{200,100,150,20}, b=a, c=a;
    assert(labels.Place(a,viewport,2));
    assert(labels.Place(b,viewport,2));
    assert(labels.Place(c,viewport,2));
    assert(a.Intersect(b).IsEmpty() && a.Intersect(c).IsEmpty() && b.Intersect(c).IsEmpty());
    // At the visible edge the whole label is retained rather than clipped.
    Rect edge{-12,0,100,20};
    assert(labels.Place(edge,viewport,2));
    assert(edge.x>=0 && edge.y>=0 && edge.Right()<=700 && edge.Bottom()<=500);
    Rect outside{-500,-500,10,10};
    assert(!labels.Place(outside,viewport,2));
    Rect tooWide{0,0,800,10};
    assert(!labels.Place(tooWide,viewport,2));
    // No overlapping completed labels even in the worst-case dense stack.
    MeasurementLabelLayout crowded;
    Rect original{300,220,100,20};
    for(int i=0;i<30;i++) {
        Rect r=original;
        bool visible=crowded.Place(r,viewport,2);
        assert(visible==(i<7));
    }
    assert(crowded.count==7);
    for(int i=0;i<crowded.count;i++) for(int j=0;j<i;j++)
        assert(crowded.occupied[i].Intersect(crowded.occupied[j]).IsEmpty());
    // Fixed memory/work bound; no growth on arbitrarily many measurements.
    MeasurementLabelLayout capped;
    Rect wide{0,0,1000,1000};
    for(int i=0;i<MeasurementLabelLayout::kMaxLabels;i++) {
        Rect r{(i%16)*30,(i/16)*30,10,10};
        assert(capped.Place(r,wide,2));
    }
    Rect free{900,900,10,10};
    assert(!capped.Place(free,wide,2));
}
'''
compiler = shutil.which("g++") or shutil.which("clang++")
if not compiler:
    raise SystemExit("A C++ compiler is required")
with tempfile.TemporaryDirectory() as folder:
    path = pathlib.Path(folder)
    cpp, exe = path / "labels.cpp", path / "labels.exe"
    cpp.write_text(fixture, encoding="utf-8")
    subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", str(cpp), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("PASS: measurement labels avoid overlap, keep edge labels inside viewport, and bound dense overlay cost.")
