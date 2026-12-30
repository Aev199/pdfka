"""Run the actual snap index and MuPDF path callbacks with platform-neutral fixtures."""
import pathlib
import shutil
import subprocess
import sys
import tempfile

src = pathlib.Path(sys.argv[1]) / "src/shared"
engine = (src / "EngineMupdf.cpp").read_text(encoding="utf-8")
walker = engine[engine.index("struct PathPointsDevice {"):engine.index("static void PathPointsAddPath(")]
fixture = r'''
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <limits>
#include <random>
#include <vector>
struct PointF { float x=0,y=0; PointF()=default; PointF(float a,float b):x(a),y(b){} bool operator!=(const PointF& o) const {return x!=o.x||y!=o.y;} };
template<class T> using Vec=std::vector<T>;
template<class T> int len(const T& v){return (int)v.size();}
template<class T> bool VecAppend(Vec<T>& v,const T& t){v.push_back(t);return true;}
template<class T> void VecReset(Vec<T>& v){Vec<T>().swap(v);}
template<class T> T* VecReserve(Vec<T>& v,int n){v.reserve(n);return v.data();}
template<class T> bool VecResize(Vec<T>& v,int n){v.resize(n);return true;}
template<class T> T* VecData(Vec<T>& v){return v.data();}
#include "MeasurementSnap.h"
struct fz_device {};
struct fz_context {};
struct fz_matrix {float a,b,c,d,e,f;};
struct fz_point {float x,y;};
fz_point fz_make_point(float x,float y){return {x,y};}
fz_point fz_transform_point(fz_point p,fz_matrix m){
    return {p.x*m.a+p.y*m.c+m.e,p.x*m.b+p.y*m.d+m.f};
}
constexpr int kMaxPathPoints=500000;
'''
fixture += walker
fixture += r'''
using Kind=MeasurementSnapKind;
void expect(MeasurementSnapResult r,Kind k,float x,float y) {
    assert(r.kind==k);
    assert(std::abs(r.point.x-x)<0.001f && std::abs(r.point.y-y)<0.001f);
}
int main() {
    MeasurementSnapIndex index;
    index.primitives={{{0,0},{100,0}},{{200,200},{200,200}}};
    assert(index.Build());
    expect(index.Find({4,2},8),Kind::Endpoint,0,0);
    expect(index.Find({49,5},8),Kind::Midpoint,50,0);
    expect(index.Find({30,3},8),Kind::Line,30,0);
    expect(index.Find({30,5},8),Kind::None,30,5);
    expect(index.Find({-10,1},8),Kind::None,-10,1);
    expect(index.Find({204,202},8),Kind::Endpoint,200,200);
    expect(index.Find({49,5},2),Kind::None,49,5);

    // Actual path callbacks: an affine transform, multiple subpaths, a close
    // edge and a curve. No connector between MoveTo subpaths or curve chord.
    index.Reset();
    Vec<PointF> old;
    PathPointsDevice dev{};
    dev.out=&old;
    dev.geometry=&index.primitives;
    dev.geometryComplete=true;
    PathPointsWalk w{&dev,{2,0,0,2,10,20},{},{},false,false};
    PathPointsMoveTo(nullptr,&w,0,0);     // (10,20)
    PathPointsLineTo(nullptr,&w,100,0);   // (210,20)
    PathPointsLineTo(nullptr,&w,100,100); // (210,220)
    PathPointsClose(nullptr,&w);         // actual diagonal (210,220)-(10,20)
    PathPointsMoveTo(nullptr,&w,200,0);   // (410,20), no connector
    PathPointsCurveTo(nullptr,&w,200,100,300,100,300,0); // (610,20), no chord
    PathPointsLineTo(nullptr,&w,300,100);
    PathPointsMoveTo(nullptr,&w,400,400); // no painted geometry at this move
    assert(dev.geometryComplete && len(old)==7 && index.Build());
    expect(index.Find({110,22},8),Kind::Midpoint,110,20);
    expect(index.Find({110,120},8),Kind::Midpoint,110,120);
    expect(index.Find({310,20},8),Kind::None,310,20);
    expect(index.Find({510,20},8),Kind::None,510,20);
    expect(index.Find({609,22},8),Kind::Endpoint,610,20);
    expect(index.Find({609,120},8),Kind::Midpoint,610,120);
    expect(index.Find({810,820},8),Kind::None,810,820);

    // Invalid geometry cannot poison partition ordering.
    index.Reset();
    float nan=std::numeric_limits<float>::quiet_NaN();
    index.primitives={{{nan,0},{0,0}},{{0,0},{100,100}}};
    assert(index.Build() && len(index.primitives)==1);
    expect(index.Find({50,50},8),Kind::Midpoint,50,50);

    // Compare the indexed result against exhaustive search on varied segments.
    std::mt19937 rng(123);
    std::uniform_real_distribution<float> coord(-2000,2000);
    index.Reset();
    for(int i=0;i<10000;++i){
        float x=coord(rng),y=coord(rng);
        VecAppend(index.primitives,{{x,y},{x+coord(rng)*0.02f,y+coord(rng)*0.02f}});
    }
    assert(index.Build());
    int maxVisited=0;
    for(int i=0;i<500;++i){
        PointF p(coord(rng),coord(rng));
        MeasurementSnapIndex::Query brute{p,8,0,{p,Kind::None}};
        for(auto s:index.primitives) MeasurementSnapIndex::TestPrimitive(brute,s);
        int visited=0;auto actual=index.Find(p,8,&visited);
        maxVisited=std::max(maxVisited,visited);
        expect(actual,brute.result.kind,brute.result.point.x,brute.result.point.y);
    }
    assert(maxVisited<1000);

    // Engineering-scale synthetic workload, with the same primitive cap as
    // the application. Test visits, not unreliable CI wall-clock thresholds.
    index.Reset();
    for(int y=0;y<500;++y) for(int x=0;x<1000;++x)
        VecAppend(index.primitives,{{float(x*20),float(y*20)},{float(x*20+10),float(y*20)}});
    auto t0=std::chrono::steady_clock::now();
    assert(index.Build());
    auto t1=std::chrono::steady_clock::now();
    maxVisited=0;
    for(int i=0;i<10000;++i){
        int x=int(rng()%1000),y=int(rng()%500),visited=0;
        expect(index.Find({float(x*20+5),float(y*20)+0.5f},2,&visited),Kind::Midpoint,float(x*20+5),float(y*20));
        maxVisited=std::max(maxVisited,visited);
    }
    auto t2=std::chrono::steady_clock::now();
    assert(maxVisited<512);
    std::printf("500000 segments: build %.1f ms; 10000 queries %.1f ms; max visits %d\n",
        std::chrono::duration<double,std::milli>(t1-t0).count(),std::chrono::duration<double,std::milli>(t2-t1).count(),maxVisited);
    // Worst case: overlapping long segments. Don't advertise an arbitrary
    // snap if the traversal budget can't cover the candidates.
    index.Reset();
    index.primitives.resize(20000,{{0,0},{1000,0}});
    assert(index.Build());
    int visits=0;
    expect(index.Find({500,1},8,&visits),Kind::None,500,1);
    assert(visits<=kMeasurementSnapQueryBudget+1);
    index.Reset();
    expect(index.Find({500,1},8),Kind::None,500,1);
    std::puts("PASS: endpoint, midpoint, projection, curved/subpath boundaries, transform, index and query cap");
}
'''
compiler = shutil.which("g++") or shutil.which("clang++")
assert compiler, "C++ compiler required"
with tempfile.TemporaryDirectory() as tmp:
    source = pathlib.Path(tmp) / "snap.cpp"
    exe = pathlib.Path(tmp) / "snap.exe"
    source.write_text(fixture, encoding="utf-8")
    subprocess.run([compiler, "-std=c++17", "-O2", "-I", str(src.resolve()), str(source), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
