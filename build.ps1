#requires -Version 7.0
param([string]$SourceDir = (Join-Path $PSScriptRoot 'upstream'))
$ErrorActionPreference = 'Stop'
$revision = 'e0b8da4bdb40942cfa0474404fbdc1a09fafe81e'
$patch = Join-Path $PSScriptRoot 'patches/workspace-prototype-e0b8da4.patch'
$dist = Join-Path $PSScriptRoot 'dist'
function Invoke-PdfkaProcess([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program $Arguments failed ($LASTEXITCODE)" }
}
if (Test-Path -LiteralPath $SourceDir) { throw "Choose a new -SourceDir. Already exists: $SourceDir" }
New-Item -ItemType Directory -Path $SourceDir | Out-Null
Push-Location -LiteralPath $SourceDir
try {
    Invoke-PdfkaProcess git @('init','-q')
    Invoke-PdfkaProcess git @('config','core.autocrlf','false')
    Invoke-PdfkaProcess git @('fetch','--depth=1','--no-tags','https://github.com/sumatrapdfreader/sumatrapdf.git',$revision)
    Invoke-PdfkaProcess git @('checkout','--detach','FETCH_HEAD')
    if ((git rev-parse HEAD) -ne $revision) { throw 'Unexpected upstream revision' }
    Invoke-PdfkaProcess git @('apply','--check',$patch)
    Invoke-PdfkaProcess git @('apply','--index',$patch)
    Invoke-PdfkaProcess git @('diff','--cached','--check')
    $expected = @('ext/mupdf/source/pdf/pdf-annot.c','src/libsumatrapdf.def','src/shared/AnnotPlacementCommon.h','cmd/gen-settings.ts','cmd/ng-gen-settings.ts','src/AnnotPlacement.cpp','src/Canvas.cpp','src/ContentEdit.cpp','src/HomePage.cpp','src/MainWindow.h','src/MeasurementToolbar.cpp','src/MeasurementToolbar.h','src/PageThumbnails.cpp','src/Settings.cpp','src/Settings.h','src/SumatraControl.cpp','src/SumatraPDF.cpp','src/Tabs.cpp','src/Toolbar.cpp','src/Toolbar.h','src/WorkspaceToolbarModel.h','src/gui/win/TabsCtrl.cpp','src/ng/Settings.cpp','src/ng/Settings.h','src/shared/AnnotPlacementCommon.cpp','src/shared/Annotation.cpp','src/shared/Annotation.h','src/shared/ContentEditCommon.cpp','src/shared/ContentEditCommon.h','src/shared/PdfContentEdit.cpp','src/shared/PdfContentEdit.h','src/shared/Commands.cpp','src/shared/Commands.h','src/shared/EngineAll.h','src/shared/EngineMupdf.cpp','src/shared/MeasurementSnap.h','src/shared/MeasurementToolbarCommon.cpp','src/shared/MeasurementToolbarCommon.h','src/shared/SumatraPDFCommon.cpp')
    if (Compare-Object $expected @(git diff --cached --name-only)) { throw 'Unexpected patch scope' }
    New-Item -ItemType Directory -Path '.work' -Force | Out-Null
    Copy-Item -LiteralPath "$PSScriptRoot/locale/ru.txt" -Destination '.work/translations.txt'
    Invoke-PdfkaProcess bun @('cmd/build.ts','-rel')
    New-Item -ItemType Directory -Path $dist -Force | Out-Null
    foreach ($file in @('SumatraPDF.exe','libsumatrapdf.dll')) {
        Copy-Item -LiteralPath "out/rel64/$file" -Destination $dist -Force
    }
    Copy-Item -Path 'COPYING*','AUTHORS*' -Destination $dist -Force
    New-Item -ItemType Directory -Path (Join-Path $dist 'locale') -Force | Out-Null
    Copy-Item -LiteralPath "$PSScriptRoot/locale/ru.txt" -Destination "$dist/locale/ru.txt" -Force
    Copy-Item -LiteralPath $patch -Destination $dist -Force
    Copy-Item -Path "$PSScriptRoot/launch/*.cmd","$PSScriptRoot/README.md" -Destination $dist -Force
    @("SumatraPDF $revision","PDFka $env:GITHUB_SHA") | Set-Content "$dist/versions.txt"
} finally {
    Pop-Location
}
