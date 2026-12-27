@echo off
setlocal
echo =======================================================
echo   PoetryPunctuator - Building Portable Windows Bundle
echo =======================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo ERROR: .venv\Scripts\python.exe not found.
    exit /b 1
)

if not exist "models\model_manifest.json" (
    echo ERROR: models\model_manifest.json not found. Run scripts\install_winning_model.py first.
    exit /b 1
)

".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm poetry-punctuator.spec
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo BUILD FAILED during PyInstaller step.
    exit /b %ERRORLEVEL%
)

echo.
echo Copying sidecar models\ into dist\PoetryPunctuator\models\ ...
robocopy "models" "dist\PoetryPunctuator\models" /E /NFL /NDL /NJH /NJS /NC /NS
if %ERRORLEVEL% GTR 7 (
    echo ERROR: Failed to copy models folder. Exit code: %ERRORLEVEL%
    exit /b %ERRORLEVEL%
)

echo.
powershell -NoProfile -Command "$sz = (Get-ChildItem -Recurse 'dist\PoetryPunctuator' -File | Measure-Object -Property Length -Sum).Sum / 1MB; Write-Host ('BUILD SUCCESSFUL! dist\PoetryPunctuator total size: {0:N1} MB' -f $sz)"
exit /b 0
