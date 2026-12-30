"""Compile the actual geometry routines with a small platform-neutral fixture."""
import pathlib
import shutil
import subprocess
import sys
import tempfile

src = pathlib.Path(sys.argv[1]) / "src/shared"
header = (src / "MeasurementToolbarCommon.h").read_text(encoding="utf-8")
code = (src / "MeasurementToolbarCommon.cpp").read_text(encoding="utf-8")

def section(text, start, end):
    return text[text.index(start):text.index(end, text.index(start))]

fixture = r'''
#include <cmath>
#include <cassert>
using std::isfinite;
struct PointF { float x=0,y=0; PointF() = default; PointF(float a,float b):x(a),y(b){} };
'''
fixture += section(header, 'enum class MeasureTool', 'constexpr double kPointsPerInch')
fixture += section(header, 'struct Measurement {', '// what the Measure window')
fixture += section(header, 'struct MeasurementTotals {', 'TempStr MeasurementsCsvTemp')
fixture += section(code, 'bool IsPolygonTool(', 'struct ScalePreset') + section(code, 'double Dist(', '// the points of m')
fixture += section(code, 'static double PolygonValue(', '// Close a polygon')
fixture += section(code, 'bool MeasurementValue(', 'TempStr MeasurementsCsvTemp')
fixture += r'''
Measurement make(MeasureTool t, int page, std::initializer_list<PointF> points) {
    Measurement m; m.tool=t; m.pageNo=page;
    for (auto p: points) m.pts[m.n++]=p;
    return m;
}
int main() {
    auto length=make(MeasureTool::Length,1,{{0,0},{3,4}});
    auto length2=make(MeasureTool::Length,2,{{0,0},{0,7}});
    auto area=make(MeasureTool::Area,2,{{1,1},{4,5}});
    auto poly=make(MeasureTool::Polygon,1,{{0,0},{4,0},{4,3},{0,3}});
    auto perimeter=poly; perimeter.tool=MeasureTool::Perimeter;
    auto volume=poly; volume.tool=MeasureTool::Volume; volume.depth=3;
    auto radius=make(MeasureTool::Radius,1,{{1,0},{0,1},{-1,0}});
    auto guide=length; guide.tool=MeasureTool::Guide;
    auto calibrate=length; calibrate.tool=MeasureTool::Calibrate;
    auto count=make(MeasureTool::Count,1,{{0,0}});
    auto incomplete=length; incomplete.n=1;
    for (double scale: {1., 2., 0.5}) {
        MeasurementTotals totals;
        for (auto m: {length,length2,area,poly,perimeter,volume,radius,guide,calibrate,count,incomplete})
            AddMeasurementTotal(totals,m,scale);
        assert(totals.length==12*scale);
        assert(totals.perimeter==14*scale);
        assert(totals.area==24*scale*scale);
        double v=0;
        assert(MeasurementValue(volume,scale,&v) && v==36*scale*scale);
        assert(MeasurementValue(radius,scale,&v) && v==scale);
        assert(!MeasurementValue(guide,scale,&v));
        assert(!MeasurementValue(incomplete,scale,&v));
        assert(!MeasurementValue(calibrate,scale,&v));
    }
}
'''
fixture = '#include <initializer_list>\n' + fixture
compiler = shutil.which('g++') or shutil.which('clang++')
assert compiler, "C++ compiler required"
with tempfile.TemporaryDirectory() as tmp:
    source=pathlib.Path(tmp)/'test.cpp'
    exe=pathlib.Path(tmp)/'test.exe'
    source.write_text(fixture)
    subprocess.run([compiler,'-std=c++17',str(source),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
print('PASS: length, perimeter and area totals, scale changes, distinct pages, excluded tools')
