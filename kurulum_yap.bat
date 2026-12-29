@echo off
setlocal
cd /d "%~dp0"
title FMU Kare - Kurulum dosyasi olustur

if not exist ".venv\Scripts\python.exe" (
  echo Once kur.bat dosyasini calistir.
  pause
  exit /b 1
)

set ISCC=
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC (
  echo Inno Setup bulunamadi. Ucretsiz kurulum hazirlama araci:
  echo   https://jrsoftware.org/isinfo.php
  echo ya da komut satirindan:  winget install JRSoftware.InnoSetup
  echo Kurduktan sonra bu dosyayi tekrar calistir.
  pause
  exit /b 1
)

echo [1/3] Program paketleniyor...
".venv\Scripts\python.exe" -m pip install pyinstaller==6.22.3 >nul || goto :hata
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --onedir --name Kare --icon simge.ico --collect-all imageio_ffmpeg ekran_yakala.py || goto :hata

echo [2/3] Lisans metinleri toplaniyor...
".venv\Scripts\python.exe" lisans_topla.py "dist\lisanslar" || goto :hata

echo [3/3] Kurulum dosyasi derleniyor...
"%ISCC%" kurulum.iss || goto :hata

echo.
echo Hazir: kurulum_cikti klasorune bak.
pause
exit /b 0

:hata
echo.
echo Hata olustu. Yukaridaki mesaji kontrol et.
pause
exit /b 1
