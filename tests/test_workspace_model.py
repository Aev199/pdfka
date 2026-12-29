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
    static_assert(kWorkspaceModeCount == 4);
    static_assert(kWorkspaceActionCount == 20);
    static_assert(kWorkspaceModeId > CmdLast + 17);
    static_assert(kWorkspaceActionId + kWorkspaceActionCount <= CmdFirstCustom);
    std::set<int> commands;
    for (int i = 0; i < kWorkspaceModeCount; i++) {
        assert(WorkspaceIsModeId(kWorkspaceModeId + i));
        assert(!WorkspaceIsModeId(kWorkspaceActionId + i));
        assert(WorkspaceActionIndex(kWorkspaceModeId + i) == -1);
        assert(kWorkspaceModes[i].label[0] && kWorkspaceModes[i].labelRu[0]);
        int visible = 0;
        for (int j = 0; j < kWorkspaceActionCount; j++) {
            const auto& action = kWorkspaceActions[j];
            assert(WorkspaceActionIndex(kWorkspaceActionId + j) == j);
            assert(action.command > CmdFirst && action.command <= CmdLast);
            assert(action.label[0] && action.labelRu[0]);
            assert(WorkspaceActionVisible(j, i) == (action.mode == kWorkspaceModes[i].mode));
            visible += WorkspaceActionVisible(j, i);
            if (i == 0) {
                assert(commands.insert(action.command).second);
            }
        }
        assert(visible == 5);
    }
    assert(!WorkspaceIsModeId(kWorkspaceModeId - 1));
    assert(!WorkspaceIsModeId(CmdFirstCustom));
    assert(WorkspaceActionIndex(kWorkspaceActionId + kWorkspaceActionCount) == -1);
    assert(!WorkspaceActionVisible(-1, 0));
    assert(!WorkspaceActionVisible(kWorkspaceActionCount, 0));
    assert(WorkspaceModeFromIndex(-1) == WorkspaceMode::View);
    assert(WorkspaceModeFromIndex(kWorkspaceModeCount) == WorkspaceMode::View);
    const int drawing[] = {CmdMeasure, CmdToggleLayers, CmdToggleLineWeights,
                          CmdToggleEngineeringDrawingEnhance, CmdZoomToSelection};
    for (int i = 0; i < 5; i++) {
        assert(kWorkspaceActions[i + 5].command == drawing[i]);
        assert(WorkspaceActionVisible(i + 5, 1));
    }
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
print("PASS: 4 modes, 20 existing command IDs, visibility/ID boundaries, drawing mappings.")
