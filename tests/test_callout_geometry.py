"""Portable regression for the callout preview geometry and MuPDF coordinate contract."""
import pathlib
import shutil
import subprocess
import sys
import tempfile

root=pathlib.Path(sys.argv[1])
s=(root/"src/shared/AnnotPlacementCommon.cpp").read_text(encoding="utf-8")
functions=s[s.index("RectF CalloutPlacementBox("):s.index("bool AnnotationPlacementFillCreate(")]
vendor=(root/"ext/mupdf/source/pdf/pdf-annot.c").read_text(encoding="utf-8")
setter=vendor[vendor.index("void pdf_set_annot_callout_line("):vendor.index("fz_point pdf_annot_callout_point(")]
assert "page_ctm = fz_invert_matrix(page_ctm)" in setter
assert "fz_transform_point(callout[i], page_ctm)" in setter
test=r'''
#include <algorithm>
#include <cmath>
#include <cassert>
struct PointF {float x=0,y=0;};
struct Point {int x=0,y=0;};
struct RectF {
    float x=0,y=0,dx=0,dy=0;
    float Right() const {return x+dx;}
    float Bottom() const {return y+dy;}
    bool Contains(PointF p) const {return p.x>=x&&p.x<Right()&&p.y>=y&&p.y<Bottom();}
};
struct DisplayModel {
    RectF page{10,20,600,900};
    DisplayModel* GetEngine(){return this;}
    RectF PageMediabox(int){return page;}
    PointF CvtFromScreen(Point p,int){return {(float)p.x,(float)p.y};}
};
'''+functions+r'''
int main(){
    DisplayModel dm;
    auto b=CalloutPlacementBox(&dm,1,{500,900});
    assert(b.x==450 && b.y==876 && b.dx==160 && b.dy==44);
    auto tiny=dm.page=RectF{0,0,60,30};
    b=CalloutPlacementBox(&dm,1,{12,5});
    assert(b.x==tiny.x && b.y==tiny.y && b.dx==tiny.dx && b.dy==tiny.dy);
    RectF box{10,20,100,40};
    auto left=CalloutBoxAttachment(box,{-5,40});
    auto right=CalloutBoxAttachment(box,{200,40});
    auto top=CalloutBoxAttachment(box,{60,-20});
    auto bottom=CalloutBoxAttachment(box,{60,100});
    auto diag=CalloutBoxAttachment(box,{-40,0});
    assert(left.x==10 && left.y==40 && right.x==110 && right.y==40);
    assert(top.x==60 && top.y==20 && bottom.x==60 && bottom.y==60);
    assert(diag.x==10 && diag.y==20);
}
'''
compiler=shutil.which("g++") or shutil.which("clang++")
assert compiler
with tempfile.TemporaryDirectory() as d:
    p=pathlib.Path(d)
    (p/"test.cpp").write_text(test,encoding="utf-8")
    subprocess.run([compiler,"-std=c++17","-Wall","-Wextra","-Werror",str(p/"test.cpp"),"-o",str(p/"test.exe")],check=True)
    subprocess.run([str(p/"test.exe")],check=True)
print("PASS: callout box clamping, attachment edge and inverse coordinate mapping")
