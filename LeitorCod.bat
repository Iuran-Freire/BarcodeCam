@echo off
setlocal
cd /d "%~dp0"

REM Garante diretório de dependências
if not exist deps mkdir deps

REM Tenta copiar as DLLs do pyzbar do venv (se existirem)
if exist "venv\Lib\site-packages\pyzbar\libzbar-64.dll" copy /y "venv\Lib\site-packages\pyzbar\libzbar-64.dll" deps\ >nul
if exist "venv\Lib\site-packages\pyzbar\libiconv.dll"   copy /y "venv\Lib\site-packages\pyzbar\libiconv.dll" deps\ >nul

REM Build
"venv\Scripts\pyinstaller.exe" --clean --onefile --name QrCam ^
  --add-data "templates;templates" ^
  --add-data "static;static" ^
  --add-binary "deps\libzbar-64.dll;." ^
  --add-binary "deps\libiconv.dll;." ^
  app.py

echo.
echo ==== Pronto! Veja em dist\QrCam.exe ====
pause
