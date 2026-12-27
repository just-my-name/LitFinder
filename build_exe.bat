@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PS_EXE=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"

rem ------------------------------------------------------------------
rem  LitFinder - PyInstaller 打包脚本（本脚本只负责打包，不修改源码）
rem  用法:
rem      build_exe.bat            -> 默认 onedir: dist\LitFinder\LitFinder.exe
rem      build_exe.bat --onefile  -> 单文件:   dist\LitFinder.exe
rem  需要先安装:  python -m pip install -r requirements-build.txt
rem ------------------------------------------------------------------

set "MODEARG="
if /I "%~1"=="--onefile" set "MODEARG=--onefile"

python -c "import PyInstaller" >nul 2>nul
if errorlevel 1 (
  echo [LitFinder] 未检测到 PyInstaller。
  echo 请先运行:  python -m pip install -r requirements-build.txt
  pause
  exit /b 1
)

echo [LitFinder] 开始打包（%MODEARG%）...
python -m PyInstaller --noconfirm --clean --windowed ^
  --name LitFinder ^
  --icon "assets\litfinder.ico" ^
  --paths "." ^
  %MODEARG% ^
  --exclude-module PySide6.QtWebEngineCore ^
  --exclude-module PySide6.QtWebEngineWidgets ^
  --exclude-module PySide6.QtWebEngineQuick ^
  --exclude-module PySide6.QtQml ^
  --exclude-module PySide6.QtQuick ^
  --exclude-module PySide6.QtQuickWidgets ^
  --exclude-module PySide6.QtQuickControls2 ^
  --exclude-module PySide6.Qt3DCore ^
  --exclude-module PySide6.Qt3DRender ^
  --exclude-module PySide6.Qt3DInput ^
  --exclude-module PySide6.Qt3DLogic ^
  --exclude-module PySide6.Qt3DExtras ^
  --exclude-module PySide6.Qt3DAnimation ^
  --exclude-module PySide6.QtMultimedia ^
  --exclude-module PySide6.QtMultimediaWidgets ^
  --exclude-module PySide6.QtCharts ^
  --exclude-module PySide6.QtDataVisualization ^
  --exclude-module PySide6.QtPdf ^
  --exclude-module PySide6.QtPdfWidgets ^
  --exclude-module PySide6.QtDesigner ^
  --exclude-module PySide6.QtTest ^
  --exclude-module PySide6.QtSql ^
  --exclude-module PySide6.QtSvg ^
  --exclude-module PySide6.QtSvgWidgets ^
  --exclude-module PySide6.QtWebSockets ^
  --exclude-module PySide6.QtBluetooth ^
  --exclude-module PySide6.QtPositioning ^
  --exclude-module PySide6.QtLocation ^
  --exclude-module PySide6.QtSensors ^
  --exclude-module PySide6.QtSerialPort ^
  --exclude-module PySide6.QtRemoteObjects ^
  --exclude-module PySide6.QtStateMachine ^
  --exclude-module PySide6.QtTextToSpeech ^
  --exclude-module PySide6.QtUiTools ^
  --exclude-module PySide6.QtXml ^
  --exclude-module PySide6.QtXmlPatterns ^
  --exclude-module PySide6.QtHelp ^
  --exclude-module PySide6.QtOpenGL ^
  --exclude-module PySide6.QtOpenGLWidgets ^
  --exclude-module tkinter ^
  --exclude-module numpy ^
  --exclude-module pandas ^
  --exclude-module PIL ^
  --exclude-module lxml ^
  --exclude-module bs4 ^
  --exclude-module pytest ^
  --exclude-module PyQt5 ^
  --exclude-module PyQt6 ^
  --exclude-module IPython ^
  --collect-all charset_normalizer ^
  litfinder_launcher.py

if errorlevel 1 (
  echo.
  echo [LitFinder] 打包失败，请查看上方错误信息。
  pause
  exit /b 1
)

set "TARGET=dist\LitFinder\LitFinder.exe"
if defined MODEARG set "TARGET=dist\LitFinder.exe"

rem Optional Authenticode signing. Set LITFINDER_SIGN_THUMBPRINT (cert in
rem CurrentUser\My) or LITFINDER_SIGN_PFX + LITFINDER_SIGN_PFX_PASSWORD.
rem A self-signed cert only helps on this PC; see docs\SIGNING.md.
if not defined LITFINDER_SIGN_THUMBPRINT if exist "tools\local-signing-thumbprint.txt" (
  set /p LITFINDER_SIGN_THUMBPRINT=<"tools\local-signing-thumbprint.txt"
)
if defined LITFINDER_SIGN_THUMBPRINT goto litfinder_dosign
if defined LITFINDER_SIGN_PFX goto litfinder_dosign
echo [LitFinder] 未发现签名证书：生成的是未签名 exe，Windows 可能提示未知发布者。
echo [LitFinder] 本机自签: 先运行 tools\create_local_code_signing_cert.ps1；公开分发需 CA 代码签名证书。详见 docs\SIGNING.md。
goto litfinder_aftersign
:litfinder_dosign
"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -File "tools\sign_executable.ps1" -ExePath "%TARGET%"
if errorlevel 1 (
  echo [LitFinder] 签名失败，未完成打包。
  pause
  exit /b 1
)
:litfinder_aftersign

echo.
if defined MODEARG (
  echo [LitFinder] 完成: dist\LitFinder.exe
) else (
  echo [LitFinder] 完成: dist\LitFinder\LitFinder.exe
  copy /Y "README.md" "dist\LitFinder\README.md" >nul
  copy /Y "LICENSE" "dist\LitFinder\LICENSE" >nul
  copy /Y "docs\SIGNING.md" "dist\LitFinder\SIGNING.md" >nul
  "%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -Path 'dist\LitFinder\*' -DestinationPath 'dist\LitFinder-portable.zip' -Force"
  if errorlevel 1 (
    echo [LitFinder] 提示: 便携 zip 生成失败，可手动压缩 dist\LitFinder 目录。
  ) else (
    echo [LitFinder] 便携包: dist\LitFinder-portable.zip（解压整个文件夹运行，配置在 exe 同目录）
  )
)
echo [LitFinder] 提示: onedir 启动更快；onefile 是单个 exe，但首次启动需解压。
echo [LitFinder] 提示: 配置/搜索词默认保存在软件目录的 config.json（不再写 APPDATA）。
pause
