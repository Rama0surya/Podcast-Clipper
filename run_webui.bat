@echo off
REM Jalankan Web UI Podcast Clipper (Windows)
REM Pakai "python -m streamlit" (bukan langsung "streamlit") supaya tetap jalan
REM walau folder Scripts pip belum ke-tambah ke PATH - ini masalah umum di Windows.
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python tidak ditemukan di PATH. Install Python dari python.org
    echo         dan pastikan centang "Add Python to PATH" saat instalasi.
    pause
    exit /b 1
)

python -m streamlit run webui/Main.py --server.port 8501
pause
