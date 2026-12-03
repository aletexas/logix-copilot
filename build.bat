@echo off
rem Crea dist\Logix_Copilot.exe (singolo file, senza console).
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Ambiente virtuale non trovato: creo .venv
    py -3.12 -m venv .venv || goto :error
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :error
)
set PY=.venv\Scripts\python.exe

echo === Test ===
"%PY%" -m pytest -q || goto :error

echo === Icona ===
"%PY%" tools\make_icon.py assets\logix_copilot.ico || goto :error

echo === Versione ===
"%PY%" tools\make_version_info.py build\version_info.txt || goto :error

echo === PyInstaller ===
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name Logix_Copilot ^
    --icon assets\logix_copilot.ico ^
    --version-file build\version_info.txt ^
    --exclude-module tkinter ^
    --exclude-module pytest ^
    --add-data "assets\terminal;assets\terminal" ^
    --collect-all winpty ^
    --collect-submodules i18n ^
    --exclude-module PySide6.QtQml ^
    --exclude-module PySide6.QtQuick ^
    --exclude-module PySide6.Qt3DCore ^
    --exclude-module PySide6.QtMultimedia ^
    --exclude-module PySide6.QtCharts ^
    --exclude-module PySide6.QtDataVisualization ^
    --exclude-module PySide6.QtPdf ^
    main.py || goto :error
if exist _build_info.py del _build_info.py

echo.
echo Creato: dist\Logix_Copilot.exe
exit /b 0

:error
if exist _build_info.py del _build_info.py
echo.
echo *** Build non riuscita ***
exit /b 1
