@echo off
rem Asistani baslatir: Ollama kapaliysa acar, sonra yerel web arayuzunu (127.0.0.1) acar.
rem Windows PC'de TEST EDILMEDI. Bu dosyada bilerek Turkce karakter yok.
chcp 65001 >nul
setlocal EnableExtensions
set "PYTHONUTF8=1"
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto kurulu
echo Kurulum bulunamadi. Once kur.bat dosyasini calistirin.
pause
exit /b 1

:kurulu
set "OLLAMA="
for /f "delims=" %%o in ('where ollama 2^>nul') do if not defined OLLAMA set "OLLAMA=%%o"
if not defined OLLAMA if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not defined OLLAMA goto baslat
"%OLLAMA%" list >nul 2>&1
if not errorlevel 1 goto baslat
echo Ollama baslatiliyor...
start "Ollama" /min "%OLLAMA%" serve
timeout /t 5 /nobreak >nul

:baslat
echo Asistan aciliyor. Kapatmak icin bu pencereyi kapatin ya da Ctrl+C.
".venv\Scripts\python.exe" -m asistan.web config.yaml
if errorlevel 1 pause
