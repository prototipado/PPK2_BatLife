@echo off
setlocal EnableExtensions EnableDelayedExpansion

rem ==========================================================
rem  BattLab-PPK2 - build script (Windows)
rem  Generates a distributable onedir package with PyInstaller
rem ==========================================================

cd /d "%~dp0"

set "APP_NAME=BattLab-PPK2"
set "VENV_DIR=.venv-build-312"
set "DIST_ROOT=dist"
set "BUILD_ROOT=build"
if /I "%~1"=="--diagnostic" (
  set "DIST_ROOT=dist-diagnostic"
  set "BUILD_ROOT=build-diagnostic"
)
if /I "%~1"=="--terminal" (
  set "DIST_ROOT=dist-terminal"
  set "BUILD_ROOT=build-terminal"
)
if /I "%~1"=="--output" if not "%~2"=="" (
  set "DIST_ROOT=dist-%~2"
  set "BUILD_ROOT=build-%~2"
)
set "DIST_DIR=%DIST_ROOT%\%APP_NAME%"
set "BUILD_LOG=%TEMP%\battlab_ppk2_build.log"

echo.
echo [1/7] Checking Python...
set "PYLAUNCH=python"
where python >nul 2>nul
if errorlevel 1 (
  where py >nul 2>nul
  if errorlevel 1 (
    echo ERROR: Python not found in PATH and the py launcher is not available.
    echo Install Python 3.12 or 3.13 and try again.
    exit /b 1
  )
  py -3.12 --version >nul 2>nul
  if not errorlevel 1 (
    set "PYLAUNCH=py -3.12"
    echo   python.exe not in PATH; using: !PYLAUNCH!
  ) else if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    set PYLAUNCH="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    echo   py launcher has no registration; using installed Python 3.12 directly.
  ) else if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" (
    set PYLAUNCH="%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    echo   py launcher has no registration; using installed Python 3.13 directly.
  ) else (
    echo ERROR: Python 3.12 or 3.13 was not found in PATH, the py launcher, or LocalAppData.
    exit /b 1
  )
)

for /f "tokens=2 delims= " %%v in ('%PYLAUNCH% --version 2^>^&1') do set "PYVER=%%v"
for /f "tokens=1,2 delims=." %%a in ("%PYVER%") do (
  set "PYMAJOR=%%a"
  set "PYMINOR=%%b"
)
echo   Python %PYVER% detected.

rem PyInstaller 6.21.0 supports up to Python 3.14 officially in recent releases,
rem but some hook/pkg combos can lag on very new Python versions. Warn on > 3.13.
set "PYWARN="
if "%PYMAJOR%"=="3" (
  if %PYMINOR% GTR 13 set "PYWARN=1"
)
if defined PYWARN (
  echo.
  echo WARNING: Python %PYVER% is newer than the recommended 3.12/3.13 for PyInstaller builds.
  echo If the build fails, install Python 3.12 or 3.13 and rerun using:
  echo   py -3.12 -m venv .venv-build
  echo   .venv-build\Scripts\python -m pip install -r requirements.txt pyinstaller
  echo   .venv-build\Scripts\python -m PyInstaller BattLab-PPK2.spec --noconfirm --clean
  echo.
)

echo.
echo [2/7] Creating/using build venv (%VENV_DIR%)...
if exist "%VENV_DIR%\Scripts\python.exe" (
  "%VENV_DIR%\Scripts\python.exe" --version >nul 2>nul
  if errorlevel 1 (
    echo   Existing build venv points to a missing Python; recreating it.
    rmdir /s /q "%VENV_DIR%"
  )
)
if not exist "%VENV_DIR%\Scripts\python.exe" (
  %PYLAUNCH% -m venv "%VENV_DIR%"
  if errorlevel 1 (
    echo ERROR: Could not create virtual environment.
    exit /b 1
  )
)

set "VPY=%VENV_DIR%\Scripts\python.exe"
set "VPIP=%VENV_DIR%\Scripts\pip.exe"

echo.
echo [3/7] Installing dependencies...
"%VPIP%" install -r requirements.txt pyinstaller >"%BUILD_LOG%" 2>&1
if errorlevel 1 (
  echo ERROR: Dependency install failed. See %BUILD_LOG%
  type "%BUILD_LOG%"
  exit /b 1
)

for /f "delims=" %%p in ('"%VPY%" -m PyInstaller --version 2^>^&1') do set "PYIVER=%%p"
echo   PyInstaller %PYIVER% ready.

echo.
echo [4/7] Cleaning previous build...
if exist "%BUILD_ROOT%" (
  attrib -R "%BUILD_ROOT%\*" /S /D >nul 2>nul
  rmdir /s /q "%BUILD_ROOT%"
)
if exist "%DIST_ROOT%" (
  attrib -R "%DIST_ROOT%\*" /S /D >nul 2>nul
  rmdir /s /q "%DIST_ROOT%"
)
if exist "%BUILD_ROOT%" (
  echo ERROR: Could not clean the previous build directory.
  exit /b 1
)
if exist "%DIST_ROOT%" (
  echo ERROR: Could not clean the previous dist directory.
  exit /b 1
)

echo.
echo [5/7] Building with PyInstaller (onedir, windowed)...
"%VPY%" -m PyInstaller "BattLab-PPK2.spec" --noconfirm --clean ^
  --distpath "%DIST_ROOT%" --workpath "%BUILD_ROOT%" >>"%BUILD_LOG%" 2>&1
if errorlevel 1 (
  echo ERROR: PyInstaller build failed. Last lines:
  echo -------------------------------------------------
  powershell -NoProfile -Command "Get-Content -Path '%BUILD_LOG%' -Tail 60"
  echo -------------------------------------------------
  exit /b 1
)

if not exist "%DIST_DIR%\%APP_NAME%.exe" (
  echo ERROR: Build finished but %DIST_DIR%\%APP_NAME%.exe was not found.
  exit /b 1
)

echo.
echo [6/7] Copying external resources next to the exe...
if not exist "%DIST_DIR%\SOC_profiles" mkdir "%DIST_DIR%\SOC_profiles"
xcopy /E /I /Y "SOC_profiles" "%DIST_DIR%\SOC_profiles" >nul
copy /Y "LICENSE" "%DIST_DIR%\LICENSE" >nul
copy /Y "README.md" "%DIST_DIR%\README.md" >nul

if not exist "%DIST_DIR%\SOC_profiles\LiIon.csv" (
  echo ERROR: SOC_profiles were not copied correctly.
  exit /b 1
)

echo.
echo [7/7] Smoke test (frozen exe, --mock --smoke-test)...
set "SMOKE_DIR=%CD%\%BUILD_ROOT%\smoke"
if exist "%SMOKE_DIR%" rmdir /s /q "%SMOKE_DIR%"
mkdir "%SMOKE_DIR%"
xcopy /E /I /Y "%DIST_DIR%" "%SMOKE_DIR%\%APP_NAME%" >nul

pushd "%SMOKE_DIR%"
"%SMOKE_DIR%\%APP_NAME%\%APP_NAME%.exe" --mock --smoke-test
set "SMOKE_EXIT=%ERRORLEVEL%"
popd

if not "%SMOKE_EXIT%"=="0" (
  echo ERROR: Smoke test failed with exit code %SMOKE_EXIT%.
  echo The packaged exe did not start/exit cleanly from a different folder.
  exit /b %SMOKE_EXIT%
)

echo   Smoke test OK (exit code 0).

rem Read version from core/version.py
"%VPY%" -c "from core.version import __version__; print(__version__)" > "%TEMP%\bppk2_ver.txt"
set /p APPVER=<"%TEMP%\bppk2_ver.txt"
set "ZIPNAME=%APP_NAME%-v%APPVER%-win64.zip"
if exist "%DIST_ROOT%\%ZIPNAME%" (
  attrib -R "%DIST_ROOT%\%ZIPNAME%" >nul 2>nul
  del /q "%DIST_ROOT%\%ZIPNAME%"
)

echo.
echo Creating %DIST_ROOT%\%ZIPNAME% ...
powershell -NoProfile -Command "Compress-Archive -Path '%DIST_DIR%\*' -DestinationPath '%DIST_ROOT%\%ZIPNAME%' -Force"
if errorlevel 1 (
  echo ERROR: Could not create zip.
  exit /b 1
)

echo.
echo ==========================================================
echo BUILD OK
echo   Python:      %PYVER%
echo   PyInstaller: %PYIVER%
echo   Output dir:  %DIST_DIR%\
echo   Zip:         %DIST_ROOT%\%ZIPNAME%
echo   Smoke test:  PASS (from %SMOKE_DIR%\%APP_NAME%)
echo ==========================================================
echo.
exit /b 0
