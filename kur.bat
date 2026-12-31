@echo off
rem ============================================================
rem  Asistan kurulumu. Cift tiklayin ya da: kur.bat [hedef klasor]
rem  Varsayilan hedef: D:\Asistan
rem  Bu dosya bulutta CALISTIRILAMADI: Windows PC'de TEST EDILMEDI.
rem  Not: Bu dosyada bilerek Turkce karakter yok (cmd kod sayfasi sorunu).
rem  Hicbir dosya silinmez; config.yaml ve veri\ klasoru korunur.
rem ============================================================
chcp 65001 >nul
setlocal EnableExtensions
set "PYTHONUTF8=1"
set "KAYNAK=%~dp0."
set "HEDEF=%~1"
if "%HEDEF%"=="" set "HEDEF=D:\Asistan"
rem Sondaki ters bolu atilir (D:\Asistan\ yerine D:\Asistan); "\." eki kok disinda onu kirpar.
for %%I in ("%HEDEF%\.") do set "HEDEF=%%~fI"
rem Surucu koku verildiyse (kur.bat D:\) icine Asistan klasoru acilir; koke kurulmaz.
if "%HEDEF:~-1%"=="\" set "HEDEF=%HEDEF%Asistan"

rem ZIP'in icinden cift tiklanirsa Windows sadece bu dosyayi gecici klasore cikarir.
if not exist "%KAYNAK%\scripts\kurulum_yardimci.py" goto kaynak_eksik
if not exist "%KAYNAK%\requirements.txt" goto kaynak_eksik
if not exist "%KAYNAK%\asistan\__init__.py" goto kaynak_eksik

echo.
echo  ==== ASISTAN KURULUMU ====
echo  Kurulacak yer: "%HEDEF%"
echo.

rem ---------- 1) Python 3.11+ ----------
echo [1/6] Python kontrol ediliyor...
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3, 11) else 1)" >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if defined PY goto python_var
python -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3, 11) else 1)" >nul 2>&1
if not errorlevel 1 set "PY=python"
if defined PY goto python_var

echo.
echo [HATA] Python 3.11 veya ustu bulunamadi.
where winget >nul 2>&1
if errorlevel 1 goto python_elle
choice /c EH /m "Python 3.12 winget ile simdi kurulsun mu? E=Evet H=Hayir"
if errorlevel 2 goto python_elle
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
echo.
echo Python kuruldu. Bu pencereyi KAPATIN ve kur.bat dosyasini TEKRAR calistirin.
pause
exit /b 1
:python_elle
echo python.org/downloads adresinden Python 3.12 kurun.
echo Kurulumda "Add python.exe to PATH" kutusunu isaretleyin. Sonra kur.bat'i tekrar calistirin.
pause
exit /b 1

:python_var
for /f "delims=" %%v in ('%PY% --version 2^>^&1') do echo        %%v bulundu.

rem ---------- 2) Kodu kopyala + config.yaml ----------
echo [2/6] Dosyalar kopyalaniyor...
%PY% "%KAYNAK%\scripts\kurulum_yardimci.py" kur --kaynak "%KAYNAK%" --hedef "%HEDEF%"
if errorlevel 1 goto hata
cd /d "%HEDEF%"
if errorlevel 1 goto hata

rem ---------- 3) Sanal ortam + paketler ----------
echo [3/6] Python paketleri kuruluyor (ilk seferde birkac dakika surebilir)...
if exist ".venv\Scripts\python.exe" goto venv_var
%PY% -m venv .venv
if errorlevel 1 goto hata
:venv_var
set "KISIT="
if exist "requirements-dogrulanmis.txt" set "KISIT=-c requirements-dogrulanmis.txt"
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt %KISIT%
if not errorlevel 1 goto paketler_tamam
if not defined KISIT goto hata
echo [UYARI] Dogrulanmis surumler kurulamadi, en yeni surumler deneniyor...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto hata
:paketler_tamam
echo        Paketler hazir.

rem ---------- 4) Ollama ----------
echo [4/6] Ollama kontrol ediliyor...
call :ollama_bul
if defined OLLAMA goto ollama_var
echo.
echo [UYARI] Ollama bulunamadi.
where winget >nul 2>&1
if errorlevel 1 goto ollama_elle
choice /c EH /m "Ollama winget ile simdi kurulsun mu? E=Evet H=Hayir"
if errorlevel 2 goto ollama_elle
winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
call :ollama_bul
if defined OLLAMA goto ollama_var
:ollama_elle
echo ollama.com/download adresinden Ollama'yi kurun, sonra kur.bat'i tekrar calistirin.
echo (Kod ve paketler kuruldu; tekrar calistirmak guvenlidir, ayarlariniz korunur.)
pause
exit /b 1

:ollama_var
call :model_klasoru
"%OLLAMA%" list >nul 2>&1
if not errorlevel 1 goto ollama_acik
echo        Ollama baslatiliyor...
start "Ollama" /min "%OLLAMA%" serve
set /a BEKLE=0
:ollama_bekle
timeout /t 2 /nobreak >nul
"%OLLAMA%" list >nul 2>&1
if not errorlevel 1 goto ollama_acik
set /a BEKLE+=1
if %BEKLE% lss 15 goto ollama_bekle
echo [HATA] Ollama 30 saniyede acilmadi. Bilgisayari yeniden baslatip kur.bat'i tekrar calistirin.
goto hata
:ollama_acik
echo        Ollama calisiyor.

rem ---------- 5) Model ----------
echo [5/6] Model indiriliyor (yaklasik 4-5 GB, internet hizina gore uzun surebilir)...
set "MODEL="
for /f "usebackq delims=" %%m in (`call ".venv\Scripts\python.exe" scripts\kurulum_yardimci.py model config.yaml`) do set "MODEL=%%m"
if not defined MODEL goto hata
echo        Model: %MODEL%
"%OLLAMA%" pull %MODEL%
if errorlevel 1 goto hata

rem ---------- 6) Kisayol + kontrol ----------
echo [6/6] Masaustu kisayolu olusturuluyor ve kurulum kontrol ediliyor...
powershell -NoProfile -ExecutionPolicy Bypass -File "%HEDEF%\scripts\kisayol_olustur.ps1" -Hedef "%HEDEF%"
if errorlevel 1 echo [UYARI] Kisayol olusturulamadi. Asistani "%HEDEF%\baslat.bat" ile acabilirsiniz.
echo.
".venv\Scripts\python.exe" scripts\kurulum_yardimci.py kontrol config.yaml
if errorlevel 1 goto hata

echo.
echo  ==== KURULUM TAMAM ====
echo  Asistani acmak icin masaustundeki "Asistan" kisayoluna ya da
echo  "%HEDEF%\baslat.bat" dosyasina cift tiklayin.
echo.
choice /c EH /m "Asistan simdi acilsin mi? E=Evet H=Hayir"
if errorlevel 2 exit /b 0
start "Asistan" "%HEDEF%\baslat.bat"
exit /b 0

:kaynak_eksik
echo.
echo [HATA] Kurulum dosyalari bu klasorde bulunamadi: "%KAYNAK%"
echo ZIP dosyasinin icinden calistirdiysaniz: ZIP'e sag tiklayin, "Tumunu ayikla" deyin,
echo sonra cikan klasordeki kur.bat dosyasini calistirin. Hicbir sey degistirilmedi.
pause
exit /b 1

:hata
echo.
echo [HATA] Kurulum yarida kaldi. Yukaridaki mesaja bakin.
echo Sorunu duzelttikten sonra kur.bat'i tekrar calistirmak guvenlidir: hicbir sey silinmez,
echo config.yaml ve notlariniz korunur, degisen kod dosyalari once yedeklenir.
pause
exit /b 1

rem ---------- yardimci: modeller D:\ altina alinsin mi (OLLAMA_MODELS) ----------
rem Ollama modelleri varsayilan olarak C:\Users\<ad>\.ollama\models altina indirir.
rem Kullanici E derse: <hedef>\ollama_modeller olusturulur, OLLAMA_MODELS kullanici
rem ortam degiskeni setx ile ayarlanir, istenirse eski modeller KOPYALANIR (silinmez),
rem acik Ollama yeni klasoru gormesi icin kapatilir (asagida yeniden acilir).
rem Hata olursa kurulum durmaz, modeller eski yerinde kalir. Windows PC'de TEST EDILMEDI.
:model_klasoru
".venv\Scripts\python.exe" scripts\kurulum_yardimci.py ollama_klasor durum --hedef "%HEDEF%"
if errorlevel 10 goto mk_pencere
if errorlevel 1 goto mk_uyari
set "MKLASOR=%HEDEF%\ollama_modeller"
echo        Not: E derseniz acik olan Ollama kapatilip yeniden acilir.
choice /c EH /m "Modeller %MKLASOR% klasorune indirilsin mi? E=Evet H=Hayir"
if errorlevel 2 exit /b 0
".venv\Scripts\python.exe" scripts\kurulum_yardimci.py ollama_klasor hazirla --hedef "%HEDEF%"
if errorlevel 1 goto mk_uyari
setx OLLAMA_MODELS "%MKLASOR%" >nul
if errorlevel 1 goto mk_uyari
set "OLLAMA_MODELS=%MKLASOR%"
echo        OLLAMA_MODELS = "%MKLASOR%" (kullanici ortam degiskeni olarak kaydedildi)
".venv\Scripts\python.exe" scripts\kurulum_yardimci.py ollama_klasor eski --hedef "%HEDEF%"
if errorlevel 1 goto mk_yeniden
choice /c EH /m "Eski modeller yeni klasore KOPYALANSIN mi? E=Evet H=Hayir (H: gerekirse yeniden indirilir)"
if errorlevel 2 goto mk_yeniden
".venv\Scripts\python.exe" scripts\kurulum_yardimci.py ollama_klasor kopyala --hedef "%HEDEF%"
if errorlevel 1 echo [UYARI] Kopyalama tamamlanamadi; eksik model asagida yeniden indirilir.
:mk_yeniden
"%OLLAMA%" list >nul 2>&1
if errorlevel 1 exit /b 0
echo        Ollama yeni klasoru kullansin diye kapatiliyor (birazdan yeniden acilacak)...
taskkill /f /im "ollama app.exe" >nul 2>&1
taskkill /f /im ollama.exe >nul 2>&1
timeout /t 3 /nobreak >nul
exit /b 0
:mk_uyari
echo [UYARI] Model klasoru degistirilemedi; modeller Ollama'nin kendi klasorune inecek.
exit /b 0
rem OLLAMA_MODELS onceki kurulumda setx ile ayarlandi ama bu pencere eski ortamla acildiysa
rem degisken sadece kayit defterindedir; asagida bu pencereden baslatilacak "ollama serve" de
rem gorsun diye deger bu pencereye de yazilir. Windows PC'de TEST EDILMEDI.
:mk_pencere
if defined OLLAMA_MODELS exit /b 0
for /f "usebackq delims=" %%v in (`call ".venv\Scripts\python.exe" scripts\kurulum_yardimci.py ollama_klasor deger --hedef "%HEDEF%"`) do set "OLLAMA_MODELS=%%v"
if defined OLLAMA_MODELS echo        OLLAMA_MODELS bu pencere icin de ayarlandi.
exit /b 0

rem ---------- yardimci: Ollama'nin yerini bul ----------
:ollama_bul
set "OLLAMA="
for /f "delims=" %%o in ('where ollama 2^>nul') do if not defined OLLAMA set "OLLAMA=%%o"
if defined OLLAMA exit /b 0
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
exit /b 0
