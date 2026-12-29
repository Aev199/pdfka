"""Portable test of the command model; not a Windows UI/build test."""

import argparse
import pathlib
import re
import shutil
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument("repo", type=pathlib.Path, help="Path to the patched SumatraPDF checkout")
args = parser.parse_args()
src = args.repo.resolve() / "src"
commands = (src / "shared/Commands.h").read_text(encoding="utf-8")
enum = re.search(r"// @gen-start cmd-enum.*?\b(enum\s*\{.*?\};)", commands, re.S)
assert enum, "Generated command enum not found"
compiler = shutil.which("g++") or shutil.which("clang++")
if not compiler:
    raise SystemExit("Need g++ or clang++ (the core test is portable, including Linux).")

test = r'''
#include <cassert>
#include <cstring>
#include <set>
#include "commands-enum.h"
#include "WorkspaceToolbarModel.h"

int main() {
    static_assert(kWorkspaceActionCount == 14);
    static_assert(kWorkspaceActionId > CmdLast + 17);
    static_assert(kWorkspaceActionId + kWorkspaceActionCount <= CmdFirstCustom);
    static_assert(!WorkspaceCompact(1100, 1100, false));
    static_assert(WorkspaceCompact(1099, 1100, false));
    static_assert(WorkspaceCompact(1920, 1100, true));
    for (int scale : {1, 2, 3}) {
        int w = 656 * scale, h = 440 * scale;
        auto fits = [=](int x, int y) { return WorkspaceDockFits(x, y, 336*scale, 320*scale, h); };
        assert(fits(w, h));
        assert(!fits(w-1, h) && !fits(w, h-1));
        assert(fits(w+1, h+1));
    }
    std::set<int> commands;
    auto check = [&](const WorkspaceActionInfo& a) {
        assert(a.label[0] && a.labelRu[0]);
        assert(a.command > CmdFirst && a.command <= CmdLast);
        assert(commands.insert(a.command).second);
    };
    for (int i = 0; i < kWorkspaceMore; ++i) {
        assert(WorkspaceActionIndex(kWorkspaceActionId + i) == i);
        check(kWorkspaceActions[i]);
    }
    assert(kWorkspaceActions[kWorkspaceMore].command == 0);
    assert(WorkspaceActionIndex(kWorkspaceActionId - 1) == -1);
    assert(WorkspaceActionIndex(kWorkspaceActionId + kWorkspaceActionCount) == -1);
    for (int cmd : {CmdMeasure, CmdToggleLayers, CmdToggleLineWeights, CmdToggleEngineeringDrawingEnhance,
                    CmdZoomToSelection, CmdToggleEditPDF, CmdFindAnnotation, CmdToggleThumbnails, CmdToggleBookmarks}) {
        assert(commands.count(cmd));
    }
    for (const auto& a : kWorkspaceExtra) check(a);
    assert(commands.size() == 24);
    for (int cmd : {CmdMergePDF, CmdInsertPdfPages, CmdPdfExtractPages, CmdPdfReplacePages, CmdRotatePdfPageRight,
                    CmdCompareWithFile, CmdRevisionOverlay, CmdReviewAnnotations, CmdToggleSplitView,
                    CmdFindInFiles, CmdProperties}) assert(commands.count(cmd));
}
'''
with tempfile.TemporaryDirectory() as d:
    tmp = pathlib.Path(d)
    (tmp / "commands-enum.h").write_text(enum.group(1), encoding="utf-8")
    (tmp / "test.cpp").write_text(test, encoding="utf-8")
    exe = tmp / "workspace-test.exe"
    subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror",
                    "-I", str(src), str(tmp / "test.cpp"), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("PASS: 13 direct actions, 11 secondary commands, compact layout, dock thresholds and ID boundaries.")
