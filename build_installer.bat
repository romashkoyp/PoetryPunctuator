@echo off
setlocal
echo =======================================================
echo   PoetryPunctuator - Building Single-File Installer
echo =======================================================
echo.

if not exist "dist\PoetryPunctuator\PoetryPunctuator.exe" goto :build_bundle
if not exist "dist\PoetryPunctuator\models\model_manifest.json" goto :build_bundle
goto :find_iscc

:build_bundle
echo Portable bundle not found or incomplete. Running build_exe.bat ...
call build_exe.bat
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo ERROR: Failed to build dist\PoetryPunctuator\ bundle.
    exit /b %ERRORLEVEL%
)

:find_iscc
set "ISCC="
for /f "delims=" %%I in ('where iscc 2^>nul') do (
    if not defined ISCC set "ISCC=%%I"
)
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"

if not defined ISCC (
    echo ERROR: Inno Setup 6 ^(ISCC.exe^) was not found.
    echo Install it with: winget install -e --id JRSoftware.InnoSetup
    exit /b 1
)

echo Using Inno Setup compiler: "%ISCC%"
echo.
"%ISCC%" installer.iss
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo INSTALLER BUILD FAILED. Exit code: %ERRORLEVEL%
    exit /b %ERRORLEVEL%
)

echo.
powershell -NoProfile -Command "$f = Get-ChildItem 'dist\installer\PoetryPunctuator-Setup-*.exe' | Sort-Object LastWriteTime -Descending | Select-Object -First 1; if (-not $f) { Write-Error 'Installer output not found in dist\installer\'; exit 1 }; $mb = $f.Length / 1MB; $hash = (Get-FileHash -Path $f.FullName -Algorithm SHA256).Hash; Write-Host ('INSTALLER BUILT: {0}' -f $f.FullName); Write-Host ('Size: {0:N1} MB' -f $mb); Write-Host ('SHA-256: {0}' -f $hash)"
exit /b %ERRORLEVEL%
