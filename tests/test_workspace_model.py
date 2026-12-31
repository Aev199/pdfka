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

# The application links against a DLL with explicit exports. Guard the
# arrow preset's native API calls as well as the command ID model.
exports = set((src / "libsumatrapdf.def").read_text(encoding="utf-8").split())
annotation = (src / "shared/Annotation.cpp").read_text(encoding="utf-8")
arrow = re.search(r"if \(args->arrowEnd\) \{(.*?)\}", annotation, re.S)
assert arrow, "Missing native arrow creation"
calls = re.findall(r"\b(pdf_[a-z_]+)\(", arrow.group(1))
assert calls and all(call in exports for call in calls), f"Unexported MuPDF API: {calls}"
assert "pdf_set_annot_line_end_style" in calls and "PDF_ANNOT_LE_CLOSED_ARROW" in arrow.group(1)
assert {"pdf_annot_intent", "pdf_set_annot_intent", "pdf_annot_callout_line", "pdf_annot_callout_style",
        "pdf_set_annot_callout_style", "pdf_set_annot_callout_point"} <= exports

test = r'''
#include <cassert>
#include <cstring>
#include <set>
#include "commands-enum.h"
#include "WorkspaceToolbarModel.h"

int main() {
    static_assert(kWorkspaceActionCount == 43);
    static_assert(kWorkspaceActionId > CmdLast + 17);
    static_assert(kWorkspaceActionId + kWorkspaceActionCount <= CmdFirstCustom);
    static_assert(!WorkspaceCompact(1100, 1100, false));
    static_assert(WorkspaceCompact(1099, 1100, false));
    static_assert(WorkspaceCompact(1920, 1100, true));
    for (int scale : {1, 2, 3}) {
        int w = 620 * scale, h = 440 * scale;
        auto fits = [=](int x, int y) { return WorkspaceDockFits(x, y, 300*scale, 320*scale, h); };
        assert(fits(w, h));
        assert(!fits(w-1, h) && !fits(w, h-1));
        assert(fits(w+1, h+1));
    }
    static_assert(kWorkspaceRailId + kWorkspaceRailCount <= CmdFirstCustom);
    static_assert(!WorkspaceShowRail(729, 650, 730, 310));
    static_assert(!WorkspaceShowRail(1024, 309, 730, 310));
    static_assert(WorkspaceShowRail(730, 310, 730, 310));
    static_assert(!WorkspaceCompactRail(false, false, 360, 360));
    static_assert(WorkspaceCompactRail(false, false, 359, 360));
    static_assert(WorkspaceCompactRail(false, true, 640, 360));
    static_assert(WorkspaceCompactRail(true, false, 640, 360));
    for (int i = 0; i <= 120; ++i) {
        assert(WorkspaceZoomPosition(WorkspaceZoomPercent(i)) == i);
        if (i) assert(WorkspaceZoomPercent(i-1) < WorkspaceZoomPercent(i));
    }
    assert(WorkspaceZoomPercent(30) == 100 && WorkspaceZoomPercent(120) == 6400);
    std::set<int> tools;
    std::set<int> commands;
    auto check = [&](const WorkspaceActionInfo& a) {
        assert(a.label[0] && a.labelRu[0]);
        assert((a.command > CmdFirst && a.command <= CmdLast) || a.command == kWorkspaceArrowCommand || a.command == kWorkspaceCalloutCommand || a.command == kWorkspaceCompactCommand);
        if (a.command == CmdMeasure) {
            assert(tools.insert(a.measureTool).second);
            commands.insert(a.command);
        } else {
            assert(a.measureTool == -1);
            assert(commands.insert(a.command).second);
        }
    };
    int tabs[WorkspaceTabCount] = {};
    for (int i = 0; i < kWorkspaceActionCount; ++i) {
        assert(WorkspaceActionIndex(kWorkspaceActionId + i) == i);
        check(kWorkspaceActions[i]);
        assert(kWorkspaceActions[i].tab >= 0 && kWorkspaceActions[i].tab < WorkspaceTabCount);
        tabs[kWorkspaceActions[i].tab]++;
    }
    int counts[] = {5,12,4,12,3,7};
    for (int i = 0; i < WorkspaceTabCount; ++i) {
        assert(tabs[i] == counts[i]);
        assert(kWorkspaceTabs[i].label[0] && kWorkspaceTabs[i].labelRu[0]);
    }
    static_assert(kWorkspaceTabId + WorkspaceTabCount <= CmdFirstCustom);
    assert(WorkspaceActionIndex(kWorkspaceActionId - 1) == -1);
    assert(WorkspaceActionIndex(kWorkspaceActionId + kWorkspaceActionCount) == -1);
    assert(tools == std::set<int>({0,4,5,6}));
    for (int cmd : {CmdMeasure, CmdToggleLineWeights, CmdToggleEngineeringDrawingEnhance, CmdToggleEditPDF,
                    CmdCreateAnnotText, CmdCreateAnnotLine, CmdCreateAnnotSquare, CmdCreateAnnotFreeText,
                    CmdAnnotationHighlightBrush}) {
        assert(commands.count(cmd));
    }
    for (const auto& a : kWorkspaceExtra) assert(commands.count(a.command));
    assert(commands.size() == 40);
    assert(commands.count(kWorkspaceArrowCommand));
    assert(commands.count(kWorkspaceCalloutCommand));
    assert(commands.count(CmdToggleEditContent));
    static_assert(WorkspaceBaseCommand(kWorkspaceCalloutCommand) == CmdCreateAnnotFreeText);
    static_assert(kWorkspaceCalloutCommand < kWorkspaceActionId);
    static_assert(WorkspaceBaseCommand(kWorkspaceArrowCommand) == CmdCreateAnnotLine);
    static_assert(kWorkspaceArrowCommand < kWorkspaceActionId);
    int rail[] = {CmdToggleThumbnails, CmdToggleBookmarks, CmdToggleLayers, CmdFindAnnotation, CmdToggleSidebar};
    for (int i = 0; i < kWorkspaceRailCount; ++i) assert(kWorkspaceExtra[i].command == rail[i]);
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
print("PASS: 6 tabs, 43 actions, 40 commands, rail, zoom slider and responsive thresholds.")
