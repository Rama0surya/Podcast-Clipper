@echo off
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [!] Python tidak ditemukan di PATH.
    echo     Install Python 3.10+ lalu jalankan ulang file ini.
    pause
    exit /b 1
)

echo Menyiapkan aset (font + sound effect)...
echo.
python setup_assets.py %*

echo.
pause
