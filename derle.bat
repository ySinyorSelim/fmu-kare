@echo off
rem Kurulum dosyasini soru sormadan uretir; ilerlemeyi derleme.log dosyasina yazar.
setlocal
cd /d "%~dp0"
set LOG=%~dp0derleme.log
echo BASLADI %date% %time% > "%LOG%"

set PY=
py -3 --version >nul 2>&1 && set PY=py -3
if not defined PY (
  python --version >nul 2>&1 && set PY=python
)
if not defined PY (
  echo HATA: Python bulunamadi >> "%LOG%"
  exit /b 1
)
%PY% --version >> "%LOG%" 2>&1

echo ADIM 1 sanal ortam >> "%LOG%"
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv >> "%LOG%" 2>&1 || goto :hata
)
echo ADIM 2 paketler >> "%LOG%"
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt pyinstaller==6.22.3 >> "%LOG%" 2>&1 || goto :hata

echo ADIM 3 paketleme >> "%LOG%"
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --onedir --name Kare --icon simge.ico --collect-all imageio_ffmpeg ekran_yakala.py >> "%LOG%" 2>&1 || goto :hata

echo ADIM 4 lisanslar >> "%LOG%"
".venv\Scripts\python.exe" lisans_topla.py "dist\lisanslar" >> "%LOG%" 2>&1 || goto :hata

echo ADIM 5 Inno Setup >> "%LOG%"
call :bul_iscc
if not defined ISCC (
  echo Inno Setup kuruluyor >> "%LOG%"
  winget install -e --id JRSoftware.InnoSetup --scope user --silent --accept-package-agreements --accept-source-agreements --disable-interactivity >> "%LOG%" 2>&1
  call :bul_iscc
)
if not defined ISCC (
  winget install -e --id JRSoftware.InnoSetup --silent --accept-package-agreements --accept-source-agreements --disable-interactivity >> "%LOG%" 2>&1
  call :bul_iscc
)
if not defined ISCC (
  echo HATA: Inno Setup kurulamadi >> "%LOG%"
  exit /b 1
)
echo ISCC: %ISCC% >> "%LOG%"

echo ADIM 6 kurulum dosyasi >> "%LOG%"
"%ISCC%" kurulum.iss >> "%LOG%" 2>&1 || goto :hata
echo BITTI %time% >> "%LOG%"
exit /b 0

:bul_iscc
set ISCC=
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
exit /b 0

:hata
echo HATA: adim basarisiz, cikis kodu %errorlevel% >> "%LOG%"
exit /b 1
