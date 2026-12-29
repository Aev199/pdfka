@echo off
setlocal
set "SUMATRA_WORKSPACE_PROTOTYPE=0"
"%~dp0SumatraPDF.exe" -for-testing %*
