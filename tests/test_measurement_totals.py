"""Compile the actual geometry routines with a small platform-neutral fixture."""
import pathlib
import re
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
#include <cfloat>
#include <string>
#include <vector>
using Str = std::string;
template<class T> using Vec = std::vector<T>;
template<class T> void VecReset(Vec<T>& v){v.clear();}
template<class T> void VecRemoveAtN(Vec<T>& v,int i,int n){v.erase(v.begin()+i,v.begin()+i+n);}
using StrVec = std::vector<Str>;
template<class T> int len(const T& v){return (int)v.size();}
template<class T> void VecAppend(Vec<T>& v,const T& x){v.push_back(x);}
#define StrL(s) Str(s)
#define dimofi(x) (int)(sizeof(x)/sizeof(x[0]))
namespace str {
   bool Eq(Str a, Str b){return a==b;}
   bool Contains(Str a,Str b){return a.find(b)!=Str::npos;}
   void ReplaceWithCopy(Str* a,Str b){*a=b;}
   Str Dup(Str a){return a;}
   void Free(Str){}
}
Str Tr(const char* s){return s;}
using std::isfinite;
struct PointF { float x=0,y=0; PointF() = default; PointF(float a,float b):x(a),y(b){} };
'''
fixture += section(header, 'enum class MeasureTool', 'constexpr double kPointsPerInch')
fixture += section(header, 'struct Measurement {', 'PageMeasurementScale MeasurementScaleForPage(')
fixture += section(header, 'struct MeasurementTotals {', 'TempStr MeasurementsCsvTemp')
fixture += section(code, 'bool IsPolygonTool(', 'struct ScalePreset') + section(code, 'double Dist(', '// the points of m')
fixture += section(code, 'PageMeasurementScale MeasurementScaleForPage(', 'void ListMeasurementDisplayUnits(')
# The app uses StrVec::Append rather than the standard vector in this one UI helper.
fixture += section(code, 'PageMeasurementScale MeasurementDisplayScale(', 'TempStr MeasurementNumberTemp(')
fixture += section(code, 'static double PolygonValue(', '// Close a polygon')
fixture += 'bool EvalLength(Str, double*) { return false; }\n'
fixture += section(code, 'int PointsNeeded(', 'double Dist(')
fixture += section(code, 'bool AddMeasurementPoint(', '// One record per finished measurement')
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
    MeasurementState state;
    state.scale=1; state.unit="pt";
    assert(SetPageMeasurementScale(&state,1,0.5,"m"));
    assert(SetPageMeasurementScale(&state,2,20,"cm"));
    assert(MeasurementScaleForPage(&state,1).scale==0.5);
    assert(MeasurementScaleForPage(&state,2).scale==20);
    assert(MeasurementScaleForPage(&state,3).unit=="pt");
    state.displayUnit=3; // mm
    assert(MeasurementDisplayScale(&state,1).scale==500);
    assert(MeasurementDisplayScale(&state,2).scale==200);
    assert(MeasurementDisplayScale(&state,3).unit=="pt");
    assert(MeasurementUnitConversion("pt","m")==0);
    assert(MeasurementUnitConversion("cm","m")==0.01);
    MeasurementTotals mixed;
    for (auto m: {length,length2,area,poly,perimeter}) {
        auto p=MeasurementScaleForPage(&state,m.pageNo);
        AddMeasurementTotal(mixed,m,p.scale*MeasurementUnitConversion(p.unit,"m"));
    }
    assert(std::abs(mixed.length-3.9)<1e-9);
    assert(std::abs(mixed.perimeter-7)<1e-9);
    assert(std::abs(mixed.area-3.48)<1e-9);
    // Interleaved sheets, newest first in the UI. Deleting a sheet must
    // preserve pending input and both page scales.
    auto count2=count; count2.pageNo=2;
    state.done={count,length2,volume,count2,length,area};
    state.RenumberMeasurements();
    state.nPts=1; state.haveCalib=true;
    assert(state.JournalIndex(-1)==-1 && state.JournalIndex(6)==-1);
    assert(state.JournalIndex(0)==5 && state.JournalIndex(5)==0);
    assert(!state.DeleteMeasurements(3,-1) && !state.DeleteMeasurements(0,6));
    assert(state.DeleteMeasurements(1,-1));
    assert(state.done.size()==3 && state.done[0].tool==MeasureTool::Length);
    assert(state.done[1].number==1 && state.done[2].tool==MeasureTool::Area);
    for(auto& m:state.done) assert(m.pageNo==2);
    assert(state.counts==1 && state.nPts==1 && state.haveCalib);
    assert(!state.DeleteMeasurements(1,-1) && state.RestoreMeasurements());
    assert(state.done.size()==6 && state.done[2].depth==3 && state.done[3].number==2);
    assert(!state.RestoreMeasurements());
    assert(state.DeleteMeasurements(0,state.JournalIndex(2)));
    assert(state.done.size()==5 && state.done[3].tool==MeasureTool::Length && state.counts==1);
    assert(state.RestoreMeasurements());
    assert(state.DeleteMeasurements(0,-1) && state.done.empty() && !state.counts);
    assert(state.RestoreMeasurements() && state.counts==2);
    assert(MeasurementScaleForPage(&state,1).scale==0.5 && MeasurementScaleForPage(&state,2).scale==20);
    assert(state.DeleteMeasurements(1,-1));
    assert(SetPageMeasurementScale(&state,1,0.5,"m"));
    assert(!state.RestoreMeasurements());
    state.nPts=0;
    assert(state.DeleteMeasurements(0,-1));
    assert(AddMeasurementPoint(&state,2,{0,0},0,""));
    assert(AddMeasurementPoint(&state,2,{3,4},0,""));
    assert(!state.RestoreMeasurements() && state.done.size()==1 && state.done[0].pageNo==2);
    state.done.clear();
    state.done.push_back(volume);
    assert(SetPageMeasurementScale(&state,1,50,"cm"));
    assert(state.done[0].depth==300);
    assert(!SetPageMeasurementScale(&state,1,1,"pt"));
    assert(MeasurementScaleForPage(&state,1).unit=="cm");
    assert(!SetPageMeasurementScale(&state,2,0,"m"));
    assert(!SetPageMeasurementScale(&state,2,1,"bad;unit"));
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
    source.write_text(fixture, encoding='utf-8')
    subprocess.run([compiler,'-std=c++17',str(source),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
print('PASS: length, perimeter and area totals, scale changes, independent page scales, mixed-unit totals, display conversion and volume depth, excluded tools')

for directory in (src.parent, src.parent / "ng"):
    settings_h = (directory / "Settings.h").read_text(encoding="utf-8")
    settings_cpp = (directory / "Settings.cpp").read_text(encoding="utf-8")
    fields = section(settings_cpp, 'const FieldInfo gFileStateFields[] = {', 'StructInfo gFileStateInfo')
    names = section(settings_cpp, 'StructInfo gFileStateInfo', '    "pages of this document')
    declared = int(re.search(r'gFileStateFields\[(\d+)\]', settings_h)[1])
    assert declared == fields.count('offsetof(FileState,')
    assert declared == int(re.search(r'static_assert\(dimof\(gFileStateFields\) == (\d+)\)', settings_cpp)[1])
    assert declared == names.count(r'\0') + 1
    assert 'MeasurementPageScales' in names and 'measurementPageScales' in fields
print('PASS: FileState settings schema counts and page-scale field')
