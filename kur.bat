@echo off
setlocal
cd /d "%~dp0"
title FMU Kare - Kurulum

set PY=
py -3 --version >nul 2>&1 && set PY=py -3
if not defined PY (
  python --version >nul 2>&1 && set PY=python
)
if not defined PY (
  echo.
  echo Python bulunamadi.
  echo Once Python kur: https://www.python.org/downloads/
  echo Kurulumda "Add python.exe to PATH" kutusunu isaretle,
  echo sonra bu dosyayi tekrar calistir.
  echo.
  pause
  exit /b 1
)

echo Sanal ortam olusturuluyor...
%PY% -m venv .venv || goto :hata
echo Gerekli paketler indiriliyor (birkac dakika surebilir)...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :hata

echo.
echo Kurulum tamam. Program aciliyor...
echo Bundan sonra "baslat.bat" ile acabilirsin.
start "" ".venv\Scripts\pythonw.exe" "%~dp0ekran_yakala.py"
timeout /t 4 >nul
exit /b 0

:hata
echo.
echo Kurulum sirasinda hata olustu. Yukaridaki mesaji kontrol et.
pause
exit /b 1
