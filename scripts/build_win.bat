@echo off
REM Windows 本機打包腳本
REM 使用前請先建立虛擬環境：python -m venv .venv && .venv\Scripts\activate && pip install -r requirements.txt pyinstaller

python -m PyInstaller --noconfirm --onedir --windowed --name "xFRAME808" --icon assets/xframe.png --version-file scripts/windows_version.txt --add-data "assets:assets" --collect-all imageio_ffmpeg main.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Build failed. Make sure you have activated the virtual environment and installed dependencies.
    exit /b %ERRORLEVEL%
)

echo.
echo Build complete. Output: dist\xFRAME808\xFRAME808.exe
echo.
echo To share, zip the entire dist\xFRAME808\ folder:
echo   powershell Compress-Archive -Path dist/xFRAME808 -DestinationPath dist/xFRAME808-3.5.2-Windows-x64-Portable.zip
echo.
echo To build the per-user internal installer (requires NSIS 3):
echo   python scripts/build_windows_internal.py --stage dist/xFRAME808 --output dist/xFRAME808-3.5.2-Windows-x64-Setup.exe
echo.
echo For the separate Inno Setup 6 release workflow:
echo   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=3.5.2 scripts\installer.iss
