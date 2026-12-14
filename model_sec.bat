@echo off
rem Aday modelleri bu bilgisayarda olcer, en iyisini onerir (scripts\model_sec.py).
rem Once modelleri indirin:  ollama pull qwen2.5:7b-instruct  /  ollama pull qwen3:8b  /  ollama pull llama3.1:8b
rem Indirilmemis model atlanir. config.yaml ancak "e" derseniz degisir (once yedek alinir).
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
".venv\Scripts\python.exe" scripts\model_sec.py config.yaml %*
echo.
pause
