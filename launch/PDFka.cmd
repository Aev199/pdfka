@echo off
setlocal
set "SUMATRA_WORKSPACE_PROTOTYPE=1"
"%~dp0SumatraPDF.exe" -for-testing -lang ru %*
