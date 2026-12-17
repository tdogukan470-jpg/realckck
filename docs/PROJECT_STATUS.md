# PROJECT_STATUS
Başlangıç: 2026-12-06. Geliştirme: Claude, günlük zamanlanmış bulut oturumlarıyla (Doğukan askerde, Yılbaşına kadar).
Hedef: Doğukan döndüğünde Windows PC'sine (Lenovo LOQ, RTX 4050 6GB, 24GB RAM) tek komutla kurulan, çalışır durumda kişisel asistan.

## Teknik kararlar
- Python 3.11+, Ollama HTTP API (localhost:11434), tool-calling destekleyen model. Aday: qwen2.5:7b-instruct / qwen3:8b / llama3.1:8b — Türkçe ve tool-calling kalitesine göre seçilecek (bulutta Ollama modeli indirilemez; testler sahte LLM ile, model seçimi kurulum günü Doğukan'ın PC'sinde `scripts/model_sec.py` ile ölçülecek).
- Arayüz: FastAPI + tek HTML sayfa, sadece 127.0.0.1'e bağlanır.
- Güvenlik: araçlar sadece config'teki izinli klasörlerde çalışır; silme yok; üzerine yazmadan önce yedek; her işlem `logs/islem_gecmisi.jsonl`'a yazılır.
- Her şey `D:\Asistan` altında.

## Güvenlik kararları (2026-12-06)
- `kok_dizin` (D:\Asistan) izinli klasörün (D:\) içinde olsa bile dosya araçlarına **her zaman kapalı** (asistan kendi kodunu/logunu/yedeğini değiştiremesin).
- Göreli yollar reddedilir; yollar `resolve()` ile çözülür, `..` ve kısayol (symlink) ile dışarı kaçış engellenir. Windows karşılaştırması büyük/küçük harf duyarsız (`os.path.normcase`).
- `ollama_url` sadece 127.0.0.1/localhost/::1 olabilir; `sunucu_host` sadece 127.0.0.1.
- Yedekler `D:\Asistan\yedekler\YYYY-MM-DD\SSDDss_ad.uzanti`, asla ezilmez (_1, _2 eki).

## Araç döngüsü kararları (2026-12-07)
- Ollama `/api/chat`, `stream=false`, `temperature=0.2`, `num_ctx=8192` (6 GB VRAM için tahmini makul değer, ölçülmedi). `trust_env=False`: sistem proxy'si yerel isteği yönlendirmesin. Yerel olmayan adres istemcide de reddedilir.
- Araç argümanları çağrıdan önce JSON şemasına göre doğrulanır (zorunlu/bilinmeyen/tip/enum); "5" → 5, "3,5" → 3.5 gibi güvenli düzeltmeler yapılır.
- Hata (bilinmeyen araç, hatalı argüman, izin hatası, araç istisnası) modele Türkçe mesajla döner; art arda 3 tur hata → dur. En fazla 8 adım; aşılırsa araçsız özet istenir.
- Küçük modellerin metin olarak yazdığı araç çağrıları (```json``` / `<tool_call>`) yakalanır; yanlış pozitif olmasın diye metnin tamamı çağrı olmalı ve araç kayıtlı olmalı.
- Araç sonucu modele en fazla 6000 karakter gönderilir (bağlam taşmasın). 2026-12-15'ten beri kesme yapıyı bozmaz: `sonucu_sigdir` geçerli JSON üretir (bkz. aşağı).
- Her araç çağrısı `arac:<ad>` olarak işlem loguna yazılır.

## Dosya araçları kararları (2026-12-08)
- 7 araç: dosya_listele, dosya_ara, dosya_oku, dosya_tasi, dosya_sil_istegi, klasor_duzen_onerisi, klasor_duzenle_uygula.
- Silme yok: `dosya_sil_istegi`, dosyayı izinli kökteki `_silinecek\` altına **aynı alt yol yapısıyla** taşır (örn. `D:\Belgeler\a.txt` → `D:\_silinecek\Belgeler\a.txt`) ve `_silinecek\_kayit.jsonl`'a asıl yerini yazar (geri alma için). `_silinecek` içindekiler aramada çıkmaz; ikinci kez "silinemez". Modülde silme fonksiyonu çağrılmadığı AST taramalı testle denetlenir.
- Taşımada hedef ezilmez (`_1`, `_2` eki); bu yüzden taşımada yedek gerekmez. Üst klasörler otomatik açılır. Farklı sürücüler arası taşımada `shutil.move` kopyalayıp kaynağı kaldırır (normal taşıma davranışı).
- Gezinme: kısayol/junction izlenmez ve listelenmez; gizli/sistem dosyaları (`$RECYCLE.BIN`, `System Volume Information`, gizli nitelikli) atlanır; D:\Asistan listede/aramada görünmez. Aramada en fazla 50.000 öğeye bakılır, derinlik ≤ 20.
- Arama Türkçe karakter ve büyük/küçük harf duyarsız ("odev" → "Ödev Notları.txt"). İçerik araması sadece metin dosyalarında (≤ 2 MB).
- Okuma: txt/md/csv... (UTF-8, BOM, yoksa cp1254), PDF (pypdf; taranmış PDF'te OCR yok, uyarı döner), DOCX (paragraf + tablolar), XLSX (openpyxl, sayfa başına ilk 200 satır; formüllerin son kaydedilmiş değeri). Tek seferde 4.000 karakter (2026-12-15'te 20.000'den düşürüldü, bkz. senaryo testleri), `baslangic` ile devamı. Eski .doc/.xls okunmaz. 50 MB üstü okunmaz.
- Klasör düzeni iki adım: `klasor_duzen_onerisi` hiçbir şey taşımaz; `klasor_duzenle_uygula` aynı planı yeniden hesaplayıp uygular (model büyük liste taşımak zorunda kalmaz). Sadece üst seviyedeki dosyalar, alt klasörlere dokunulmaz. Onay butonu arayüzle (madde 7) gelecek; şimdilik onay sadece sistem talimatına/araç açıklamasına dayanıyor.

## Not/günlük kararları (2026-12-09)
- Depolama: `D:\Asistan\veri\notlar.db` (SQLite, Python'la gelir). Notlar asistanın kendi klasöründe; dosya araçları oraya erişemez.
- 7 araç: not_ekle, notlari_ara, not_guncelle, not_arsivle, gunluk_ozet, haftalik_ozet, notlari_disa_aktar. `asistan.araclar.tum_araclar()` dosya + not araçlarının hepsini verir.
- Silme yok: `not_arsivle` notu gizler, geri alınabilir. Modülde `DELETE FROM`/`DROP TABLE`/remove/unlink olmadığı AST testiyle denetlenir.
- `not_guncelle` önce eski hâli `not_gecmisi` tablosuna yazar (yedek). `ekle=true` metni sona ekler.
- Tarih: 'bugün', 'dün', 'yarın', `2026-12-09`, `09.12.2026`, `9/12/2026`. Anlaşılmazsa modele Türkçe hata döner ("geçen salı" gibi göreli ifadeler desteklenmiyor).
- Arama: bütün kelimeler geçmeli, Türkçe karakter/büyük harf duyarsız; `%` ve `_` kaçışlanır. Etiket: virgüllü liste + metindeki `#etiket`ler; Türkçe küçük harf (`İş` → `iş`; Python'un `lower()`'ı `İ`'yi bozduğu için ayrı fonksiyon).
- Özetler: araç notları + etiket sayıları + o günkü asistan işlem sayıları (işlem logundan) döndürür; özet metnini model yazar. Modele en fazla 12.000 karakter not metni gider. Hafta = Pazartesi-Pazar.
- Dışa aktarım: varsayılan bu ayın notları → `D:\Asistan\veri\disa_aktarim\notlar_<baş>_<bit>.md`, ya da izinli bir klasöre (guvenli_yol). UTF-8 BOM'lu (eski Not Defteri için). Dosya varsa önce yedeklenir.

## Word/Excel kararları (2026-12-10)
- 4 araç (`asistan/araclar/ofis.py`): docx_olustur, docx_ozetle, xlsx_analiz, xlsx_olustur. Düz okuma için `dosya_oku` zaten var (ayrı xlsx_oku yazılmadı).
- Ezme yok: var olan dosyaya yeni ad (_1). `uzerine_yaz=true` → önce `yedekle()`, sonra yaz. Yazım geçici dosyaya yapılıp `os.replace` ile yerine konur. Hedef Excel/Word'de açıksa (Windows kilidi) içerik `ad_1.xlsx` olarak bırakılır ve Türkçe hata döner (Linux'ta taklitle test edildi).
- docx_olustur: basit Markdown (`#`, `##`, `-`, `1.`, `**kalın**`) + isteğe bağlı tablo. Calibri 11.
- docx_ozetle: başlıklar, kelime/tablo sayısı, en fazla 15.000 karakter metin; özeti model yazar, kesildiyse uyarı.
- xlsx_olustur: sayfa listesi (ad, basliklar, satirlar, toplam_satiri). "1.234,56"→1234.56, "3,5"→3.5, "1.250"→1250 (Türkçe binlik), "09.12.2026"→tarih (DD.MM.YYYY), baştaki 0 korunur (telefon). Toplam satırı `=SUM()` formülü; aynı toplam Python'da Decimal ile kesin hesaplanıp sonuçta döner (openpyxl formül hesaplamaz).
- Formül güvenliği: izin listesi (SUM, AVERAGE, IF, ROUND, SUMIF, VLOOKUP...); WEBSERVICE, HYPERLINK, INDIRECT, DDE (`|`), dış dosya (`[`), URL, başka sayfa (`!`) reddedilir.
- xlsx_analiz: sütun başına tür (sayı/tarih/metin), toplam/ortalama/min/max (Decimal), boş, sık değerler; grup_sutun+deger_sutun ile gruba göre toplam. Sayfa/sütun adı eşleşmesi Türkçe karakter duyarsız. Sonucu kayıtlı olmayan formül hücrelerini sayar ve uyarır. En fazla 100.000 satır.
- Sınırlar: 10 sayfa, 5000 satır, 50 sütun (oluşturmada).

## Hesap kararları (2026-12-11)
- 5 araç (`asistan/araclar/hesap.py`): hesapla, birim_cevir, geometri, yuzde_hesapla, tarih_hesapla. Hiçbiri dosyaya dokunmaz (`degistirir=False`).
- `hesapla`: `eval`/`exec` YOK (AST testiyle denetlenir). `ast.parse(mode="eval")` + izin listesi: sayılar, + - * / // % **, parantez, izinli fonksiyonlar, `pi`, `e`. Öznitelik, indeks, lambda, karşılaştırma, metin, ad=değer argüman reddedilir.
- Kesinlik: dört işlem ve tam sayı üsleri `Fraction` ile (0,1+0,2 = 0,3 tam). Kök/trig/log/π float; sonuçta `kesin: false` + "Yaklaşık" notu. Tam kare kökler kesin (kok(2,25)=1,5). Devirli sonuçta `kesir` (örn. 1/3) da verilir.
- Trigonometri DERECE ile (sin(30)=0,5); tam açılardaki kayan nokta gürültüsü temizlenir. `log` 10 tabanlı, `ln` doğal (okuldaki gibi). `yuvarla` okul usulü (2,5→3), Python'un bankacı yuvarlaması değil.
- Yazım kolaylıkları: `×`, `÷`, `^`, `²`, `√`, `π`, baştaki `=`; önek yüzde `1500*%18` = 1500×0,18 (`10 % 3` mod olarak kalır). Türkçe ondalık (`3,5`, `1.234,56`) SADECE fonksiyon çağrısı olmayan ifadelerde çevrilir; fonksiyon içinde virgül argüman ayırıcıdır. Tek başına `1.250` = 1,25 (Python yazımı) — model nokta ile ondalık yazmaya yönlendirildi. Çevrilen ifade sonuçta `yorumlanan` olarak döner.
- DoS sınırları: ifade ≤ 500 karakter, ≤ 300 AST düğümü, ara sonuç ≤ 14.000 bit (≈4200 basamak; Python'un int→metin sınırı 4300), üs ≤ 10.000, faktöriyel ≤ 1000. 30 basamaktan büyük sonuç bilimsel gösterimle ("9,33262×10^157") ve basamak sayısıyla döner.
- Çıktı: `sayi` (JSON), `metin` (Türkçe biçim 1.234,56), `kesin`.
- `birim_cevir`: kesin çarpanlar (Fraction). Dönüm = 1000 m² (yasal dekar; uyarıda eski dönüm notu). KB = 1024 bayt (Windows gibi; uyarı verilir). Galon = ABD galonu. "km/s" Türkçe alışkanlıkla km/saat sayılır (uyarı verilir). Sıcaklık C/F/K, mutlak sıfır altı reddedilir.
- `geometri`: 12 şekil (kare, dikdörtgen, üçgen [taban-yükseklik ya da 3 kenar/Heron], daire, yamuk, paralelkenar, küp, dikdörtgen prizma, silindir, küre, koni, piramit); her sonuçla formül metni ve birim (m², m³).
- `yuzde_hesapla`: yuzdesi, oran, degisim, ekle (zam/KDV), indir, dahilden_haric (KDV'siz tutar + KDV tutarı); para için `kurus_yuvarlamali` (2 basamak) de döner.
- `tarih_hesapla`: fark (gün, hafta+gün, iş günü Pzt-Cum; resmi tatiller düşülmez) ve ekle (gün adıyla). Tarih ayrıştırma notlar modülündeki `tarih_coz` ile ortak.
- Koordinat dönüşümü (pyproj) yapılmadı; NEXT_ACTIONS'ta bonus olarak bekliyor.

## Web arayüz kararları (2026-12-12)
- `asistan/web/sunucu.py` (FastAPI) + `asistan/web/static/index.html` (tek dosya, CSS/JS içinde, CDN/dış font yok → internetsiz çalışır). Başlatma: `py -m asistan.web config.yaml` (tarayıcıyı açar; `--tarayici-acma` ile açmaz). uvicorn sadece `127.0.0.1`'e bağlanır (config + `calistir()` iki kez denetler).
- Onay akışı `Ajan` içinde: `onay_gerekli(arac)` True olan çağrıda döngü durur (`durum="onay_bekliyor"`, `bekleyen`), `devam_et(bekleyen, onaylandi)` kaldığı yerden sürer. Aynı turdaki birden çok değişiklik ayrı ayrı sorulur. Hatalı argümanlı/bilinmeyen çağrıda onay sorulmaz (hata modele döner). Reddetme hata sayacını artırmaz; modele "ONAYLAMADI, tekrar deneme" mesajı gider. Onay beklerken yeni mesaj yazılırsa bekleyen işlem "yapılmadı" olarak kapanır (model çağrılmadan, geçmiş tutarlı kalır). Onay kimliği tek kullanımlık. Onay ve red işlem loguna (`web:onay`, `reddedildi`) yazılır.
- Onay sorulan araçlar: `degistirir=True` olanların hepsi, `onaysiz_araclar` hariç. Varsayılan onaysız: not_ekle, not_guncelle, not_arsivle (sadece asistanın kendi SQLite'ı, geri alınabilir). Onay güvenlik kuralını aşamaz: izin dışı yol onaylansa da araçta reddedilir (testli).
- Tarayıcı saldırılarına karşı: Host başlığı `127.0.0.1:port`/`localhost:port` olmalı (DNS rebinding); Origin varsa yerel olmalı; her POST'ta `X-Asistan-Anahtar` (her açılışta `secrets.token_urlsafe(32)`, sadece sayfaya gömülü) → başka site CSRF ile "taşı/onayla" isteği atamaz. `X-Frame-Options: DENY` + CSP `frame-ancestors 'none'` (onay butonuna tıklatma hilesi yok), `connect-src 'self'`. /docs, /openapi.json kapalı.
- Model/araç çıktısı sayfaya sadece `textContent` ile eklenir (dosya içeriğinden gelen HTML/script çalışmaz; Chromium'da denendi). Markdown biçimlendirme yok (`**kalın**` düz görünür).
- Sohbet durumu bellekte: en fazla 50 sohbet; modele sistem mesajı + karakter bütçesine sığdırılmış geçmiş (2026-12-17'den beri; önceden son 40 mesaj, bkz. aşağı). Tek kilit: aynı anda tek model çağrısı (tek GPU). Model hatası (Ollama kapalı) 200 + `durum="model_hatasi"` ile Türkçe döner, sunucu çökmez.
- Yükleme: tarayıcı sürüklenen dosyanın gerçek yolunu vermez, bu yüzden kopyası alınır. Önce `D:\Asistan\veri\gecici`'ye yazılır, bitince `yukleme_klasoru`'na (varsayılan `<ilk izinli klasör>\Asistana_Gelenler`, guvenli_yol ile denetlenir) ezmeden (`_1`) taşınır. Ad temizlenir (yol parçaları, `<>:"|?*`, CON/PRN/LPT1..., 150 karakter). En fazla 50 MB; aşan/yarım kalan dosya silinmez, geçici klasörde `.yarim` olarak kalır.
- Yeni bağımlılıklar: fastapi, uvicorn, python-multipart.

## Kurulum kararları (2026-12-13)
- `kur.bat` (repo kökü) → Python 3.11+ kontrolü (`py -3`, yoksa `python`; yoksa winget ile Python 3.12 teklif, E/H) → `scripts\kurulum_yardimci.py kur` (SADECE standart kütüphane; venv yokken sistem Python'uyla çalışır) → `D:\Asistan\.venv` + `pip install -r requirements.txt` → Ollama bul (`where ollama`, yoksa `%LOCALAPPDATA%\Programs\Ollama\ollama.exe`; yoksa winget `Ollama.Ollama` teklifi), kapalıysa `ollama serve` (30 sn bekler) → `ollama pull <config'teki model>` → `scripts\kisayol_olustur.ps1` ile masaüstü kısayolu (`GetFolderPath('Desktop')`, OneDrive'lı masaüstü dahil) → `kurulum_yardimci.py kontrol`.
- Hedef varsayılan `D:\Asistan`; `kur.bat C:\Asistan` ile değişir. D: yoksa Türkçe hata + örnek komut. Hedef C: ise izinli klasörler bütün C:\ DEĞİL, `%USERPROFILE%\Documents/Desktop/Downloads` (güvenlik). Ayrı sürücüde (D:, E:) o sürücünün kökü.
- Kopyalama: `asistan, scripts, tests, docs, README.md, requirements.txt, pyproject.toml, config.ornek.yaml, kur.bat, baslat.bat`. `__pycache__/.git/.pyc` ve kısayollar atlanır. `config.yaml, veri, logs, yedekler, .venv` ASLA değiştirilmez. Değişen her dosya önce `yedekler\kurulum_<YYYYMMDD_HHMMSS>\`'e yedeklenir (klasör ezilmez, `_1`). Aynı içerikli dosya yeniden yazılmaz. Yeni sürümde olmayan eski dosyalar silinmez. Kaynak = hedef ise (repo doğrudan D:\Asistan'a açıldıysa) kopyalama atlanır. Kopyalama `logs\islem_gecmisi.jsonl`'a `kurulum:kopyala` olarak yazılır.
- `config.yaml` sadece yoksa oluşturulur (`open(..., "x")`, yarışta bile ezmez); `config.ornek.yaml`'daki yorumlar korunur, yalnız `kok_dizin` ve `izinli_klasorler` satırları değişir.
- `.bat`/`.ps1` dosyaları bilerek **sadece ASCII** (cmd kod sayfası ve PowerShell 5.1'in BOM'suz dosyayı ANSI okuması yüzünden) ve CRLF; `.gitattributes` ile `-text` (git dönüştürmez, ZIP'te de CRLF). Türkçe karakterli mesajlar Python'dan basılır (`chcp 65001` + `PYTHONUTF8=1` + `stdout.reconfigure`).
- `.bat`'lerde `del/rd/rmdir/erase/format` yok (testle denetlenir); yardımcıda `remove/unlink/rmtree` yok (AST testi). Sunucu adresi .bat'te verilmez; config'teki 127.0.0.1 kuralı geçerli.
- `baslat.bat`: `.venv` yoksa "önce kur.bat" der; Ollama kapalıysa `ollama serve`'ü simge durumunda açıp 5 sn bekler; `python -m asistan.web config.yaml`; hata olursa pencere açık kalır (`pause`).
- Ollama modelleri `%USERPROFILE%\.ollama\models`'da kalır (D:\Asistan dışında); `OLLAMA_MODELS` ile taşıma denenmedi.

## Model seçimi kararları (2026-12-14)
- Kod `asistan/model_sec.py` (test edilebilir), komut satırı `scripts/model_sec.py`, çift tık `model_sec.bat`.
- 12 sabit Türkçe görev: çarpma, KDV, birim, tarih, not al, not ara, dosya ara, dosya oku, silme isteği, Excel oluştur, Excel analiz, araçsız sohbet. Görev seti değişirse eski raporlarla karşılaştırma bozulur.
- Her görev sistemin TEMP klasöründe yeni bir kum havuzunda (sahte `Asistan` + tek izinli `Belgeler`) gerçek araçlarla çalışır; onay sorulmaz çünkü izinli klasör sadece kum havuzudur. Kullanıcının dosyaları/notları/logları etkilenmez (testle denetlendi). Kum havuzu iş bitince temizlenir (sadece betiğin kendi oluşturduğu geçici klasör).
- Puan: araç (40: beklenen araçlardan biri başarıyla çağrıldı; sohbette hiç araç çağrılmadı) + sonuç (40: cevapta doğru sayı / dosya gerçekten oluştu / not eklendi / dosya `_silinecek`'e taşındı) + Türkçe (20: kaba sezgisel denetim; İngilizce ağırlıklı ya da Çince/Japonca/Korece karakterli cevap = 0). Kafadan doğru hesap araç puanı almaz.
- Öneri: en yüksek puan; en iyiye 3 puandan yakın olanlar arasında görev başına ortalama süresi en kısa olan.
- Isınma çağrısı ("Merhaba") puana katılmaz, ilk yükleme süresi ayrı yazılır. GPU oranı Ollama `/api/ps` (`size_vram/size`).
- config.yaml'a yazma: sadece kullanıcı "e" derse ya da `--uygula`; pencere yoksa (etkileşimsiz) yazmaz. Sadece üst düzey `model:` satırı değişir, yorumlar korunur; yeni metin `ayarlari_dogrula`'dan geçmezse yazılmaz; önce `yedekler\YYYY-MM-DD\` yedeği, sonra geçici dosya + `os.replace`; işlem loga yazılır. Model adı `[A-Za-z0-9._:/-]` dışı karakter içeremez (YAML enjeksiyonu yok).
- İndirilmemiş adaylar atlanır (`ollama pull` komutu yazılır); betik kendisi model indirmez.
- Ollama istemcisine eklenenler: `gpu_orani()`; yanıt başındaki `<think>...</think>` bloğu ayıklanır (qwen3 için; gerçek qwen3 ile denenmedi).

## Uçtan uca senaryo testleri ve bulunan kırıklar (2026-12-15)
- `tests/test_senaryolar.py`: web API (TestClient) + gerçek araçlar + sahte model. Sahte model sabit yanıt vermez; bir önceki aracın **modele giden mesaj metnini** okuyup sonraki çağrıyı ondan üretir. Her senaryoda "hiçbir araç sonucu modele kesilmiş/bozuk JSON gitmedi" denetlenir. Testler için bağımlılıksız PDF üretici: `tests/pdf_yardimci.py`.
- Senaryolar: (1) Belgeler'deki faturaları (PDF + DOCX + TXT) Excel'e dök: dosya_ara → 3× dosya_oku → hesapla ("1.250,50 + 980,25 + 2.400,00") → xlsx_olustur (onay) → xlsx_analiz; (2) iki not al → bugünü özetle (geçmiş korunuyor) → Markdown'a dışa aktar (onay); (3) PDF'i arayüzden yükle → parça parça oku → özetle (3, 12, 30 sayfa); (4) Masaüstünü türe göre düzenle: öneri (onaysız, hiçbir şey taşınmaz) → "evet uygula" → onay → 7 dosya taşındı, alt klasöre dokunulmadı / reddedilince hiçbir şey taşınmadı; (5) 150 dosyalı klasör önerisi.
- **Bulunan kırık 1 (düzeltildi):** `dosya_oku` 20.000 karakter döndürüyordu ama ajan araç sonucunu 6.000 karakterde düz kesiyordu → model 12 sayfalık PDF'in 7-12. sayfalarını hiç görmüyordu, `devami_var` alanı da kesilip kayboluyordu (model PDF'i tam okudum sanıyordu). Düzeltme: parça 4.000 karakter; `devami_var`/`sonraki_baslangic`/`talimat` metinden ÖNCE gelir.
- **Bulunan kırık 2 (düzeltildi):** PDF okuyucu ilk ~20.000 karakterden sonra sayfa çıkarmayı bırakıyordu; `baslangic` ile devam edilse bile sonraki sayfalara hiç ulaşılamıyordu. Düzeltme: `baslangic + 4000` karaktere kadar çıkarır; sayfa kaldıysa `devami_var` (toplam karakter "en az N" olarak yazılır).
- **Bulunan kırık 3 (düzeltildi):** Düz kesme JSON'u bozuyordu (150 dosyalı klasör önerisinde geçersiz JSON). Düzeltme: `ajan.sonucu_sigdir` — sığmazsa önce 10'dan çok öğeli en büyük liste yarıya iner ("...[N öğe daha var]"), yoksa en uzun metin kısalır ("[kısaltıldı: X karakterin ilk Y karakteri]"), en üste "uydurma, eksik olduğunu söyle" uyarısı eklenir; sonuç her zaman geçerli JSON. Az sayıda uzun not varsa hepsi görünür, her biri kısalır.
- **Bulunan kırık 4 (düzeltildi):** `xlsx_analiz` TOPLAM satırını veri sayıyordu → Excel'de açılıp kaydedilmiş (formül sonucu hücrede duran) ya da elle "Genel Toplam" satırı yazılmış dosyada toplam iki katına çıkardı. Düzeltme: ilk dolu hücresi Toplam/Genel Toplam/Ara Toplam/Total olan ya da `=SUM(`/`=TOPLA(` içeren satırlar atlanır, `toplam_satiri_atlandi` ile söylenir.
- `klasor_duzen_onerisi` planı modele kısa gider (en fazla 40 dosya, sadece `dosya` + `klasor`; `plan_gosterilen`); uygulama yine bütün dosyalara yapılır. `klasor_duzenle_uygula` sonucuna klasör başına `ozet` eklendi.
- **Bilinen eksik (açık):** ~40.000 karakterlik (≈30 sayfa) PDF bir turda okunamaz: 4.000'lik parçalarla 10 okuma gerekir, adım sınırı 8. Ayrıca bağlam: araç tanımları tek başına ~12.000 karakter (ölçüldü), 12 sayfalık PDF okununca son çağrıda mesajlar ~15.400 karakter (ölçüldü) → 8192 token sınırına yakın ya da üstünde olabilir (token sayısı TAHMİN, ölçülmedi; Ollama taşınca baştaki mesajları atar). Çözüm önerisi NEXT_ACTIONS'ta: parça parça özetleyen `belge_ozetle` aracı. Test `xfail(strict)` olarak duruyor.
- **Bilinen davranış (açık):** `klasor_duzenle_uygula` planı yeniden hesaplar; öneri ile onay arasında klasöre yeni dosya gelirse o da taşınır. Onay kutusunda sadece klasör + yöntem görünür, dosya listesi görünmez.

## Belge özeti ve bağlam ölçümü kararları (2026-12-16)
- Yeni araç `belge_ozetle` (`asistan/araclar/belge.py`): PDF/DOCX/TXT/MD/XLSX metni ~3.000 karakterlik parçalara bölünür (satır sınırında; PDF'te parça etiketine sayfa aralığı yazılır), her parça modele **ayrı, araç tanımı olmayan, 2 mesajlık** (sistem + parça) bir çağrıyla özetletilir; parça özetleri toplamı 6.000 karakteri aşarsa gruplar hâlinde kademeli birleştirilir (en fazla 6 kademe, model geveze yazarsa her ara özet 1.500 karakterde kesilir → döngü her zaman biter); sonra tek son özet. Ajanın bağlamına **sadece son özet** girer (tek araç çağrısı = 1 adım).
- Seçenekler: `odak` (örn. "tarihler ve tutarlar", sistem mesajına eklenir), `uzunluk` kisa/orta/uzun (parça 3/5/8, son özet 5/10/15 madde), `baslangic`. Bir seferde en fazla 150.000 karakter (~50 parça) özetlenir; fazlası `devami_var` + `sonraki_baslangic` + uyarı ile bildirilir.
- Dosyaya dokunmaz → onay istemez. İzin denetimi diğer okuma araçlarıyla aynı (`okunacak_dosya`): izinli klasör dışındaki dosyanın içeriği modele hiç gitmez (testli).
- Araçlara model erişimi: `Arac.llm_gerekir=True` ise ajan fonksiyonu `llm=` ile çağırır. `llm` şemada yoktur; model bu parametreyi veremez ("bilinmeyen parametre" hatası, testli).
- `dosya.py`: `okunacak_dosya()` + `metin_cikar()` ortak hâle getirildi (dosya_oku ve belge_ozetle aynı okuyucuyu kullanır).
- Ajan sistem mesajına "belge özetinde belge_ozetle kullan" kuralı eklendi.
- **Bağlam ölçümü:** her model çağrısı (`ajan`, `ajan_adim_siniri`, `belge_ozetle`) `logs/islem_gecmisi.jsonl`'a `islem: "llm_cagrisi"` olarak yazılır: mesaj sayısı, mesaj karakteri, araç tanımı karakteri ve Ollama verirse `prompt_eval_count` (gerçek token), `eval_count`, `sure_sn`, `num_ctx`. `prompt_eval_count ≥ %90 num_ctx` ise `baglam_uyarisi` (Ollama istemin başını kesmiş olabilir). Ollama alan adları belgelerden; **gerçek Ollama ile doğrulanmadı**.
- **Ölçüm (karakter, bulutta):** 24 aracın tanımları 12.805 karakter (ajanın her çağrısına girer); sistem mesajı 609 karakter. Türkçe JSON'da karakter/token oranı bilinmiyor; kaba tahminle araç tanımları tek başına 3.500-4.500 token olabilir (TAHMİN) — 8192'nin yarısına yakın. PC'de `prompt_eval_count` ile ölçülecek (NEXT_ACTIONS #24).

## Bağlamı küçültme kararları (2026-12-17)
- **Araç tanımları 12.805 → 8.796 karakter** (ölçüldü, `json.dumps` varsayılan biçim; boşluksuz biçimde 8.188). Açıklama metni 4.200 → 2.131 karakter. Hedef ≤ 7.000'e **ulaşılamadı**: kalan ~6.500 karakter JSON iskeleti (24 araç × `{"type": "function", "function": ...}` + 79 parametrenin `{"type": ...}` kalıbı); daha aşağısı ancak modele daha az araç göndermekle olur (istek başına araç grubu seçimi) — bu, modelin yanlış araç grubunu kaçırma riski taşıdığı için PC ölçümü görülmeden yapılmadı. JSON iskeleti İngilizce/ASCII olduğu için Türkçe metne göre token başına daha çok karakter içerir (TAHMİN), yani token kazancı karakter kazancından büyük olabilir.
- Nasıl kısaltıldı: (1) açıklamalar tek cümleye indi, kritik yönlendirmeler korundu (SİLİNMEZ/_silinecek, ÖNERİ/taşımaz, "onaylayınca", "dosya_oku yerine", KESİN, kafadan toplama, xlsx örneği — testle denetleniyor); (2) ayrıntı hata mesajına taşındı: hesapla'nın fonksiyon listesi, birim listesi, geometri ölçüleri (`Eksik ölçü: 'en' ya da 'kenar' ya da 'a'`) — model yanlış yaparsa Türkçe hata tam listeyi verir; (3) tarih yazımı ve "tam yol" örneği 9 parametrede tekrarlanmak yerine sistem mesajında bir kez; (4) seyrek kullanılan isteğe bağlı parametreler modelden gizlendi (fonksiyonlar hâlâ kabul eder, varsayılan değerle çalışır): `dosya_listele.gizli_dahil/azami`, `dosya_ara.derinlik/azami`, `notlari_ara.azami`, `birim_cevir/geometri/yuzde_hesapla.basamak` (hesapla'da `basamak` duruyor); (5) boş `"required": []` gönderilmiyor.
- **Geçmiş karakter bütçesi** (`asistan/baglam.py`, `gecmisi_sigdir`): modele giden geçmiş `baglam_token`'a orantılı bütçeye sığdırılır (8192 → 6.000 karakter; TAHMİN, ~3 karakter/token varsayımı). Sırayla: sığıyorsa dokunma → eski turların araç sonuçlarını 400 karaktere kısalt (geçerli JSON, kısa alanlar korunur) → eski turlardan araç çağrı/sonuçlarını çıkar, kullanıcı/asistan metnini koru → en eski turları at. Son tur her zaman tam kalır; kesim tur sınırında (yarım araç çağrısı modele gitmez); girdi değiştirilmez (onay bekleyen durum aynı nesneleri tutuyor). `Ajan.calistir` uygular (her çağıran faydalanır); web sunucusu ayrıca bellekte en fazla 40 mesaj / 60.000 karakter saklar.
- **Ölçüm (bulutta, karakter):** 10 tur boyunca her turda ~5.000 karakterlik dosya okunan sohbette modele giden en büyük mesaj toplamı: eski (son 40 mesaj) 45.248 → yeni 10.561 karakter.
- Yeni ayar `baglam_token` (config.yaml, varsayılan 8192, 2048-32768): Ollama `num_ctx` olarak gönderilir (sunucu, model_sec, kurulum kontrolü, ollama_dene) ve geçmiş bütçesini belirler. Eski config.yaml'larda yoksa 8192.
- `scripts/baglam_raporu.py`: işlem logundaki `llm_cagrisi` kayıtlarından en büyük/ortanca `prompt_eval_count`, uyarı sayısı ve **ölçülen karakter/token oranı**; öneri: yetiyor / sınırda / "12288 deneyin, `ollama ps` ile %100 GPU kontrol edin". Sadece okur. KURULUM.md'ye "Bağlam boyutu" bölümü eklendi. PC'de test edilmedi.

## Durum (2026-12-17 sonu)
| Bileşen | Durum | Test |
|---|---|---|
| `asistan/config.py` (config.yaml okuma + doğrulama) | Yazıldı | pytest (Linux), PC'de test edilmedi |
| `asistan/guvenlik.py` (yol denetimi, yedekleme) | Yazıldı | pytest (Linux + ntpath ile Windows kuralları), PC'de test edilmedi |
| `asistan/islem_log.py` (JSONL işlem kaydı) | Yazıldı | pytest (Linux), PC'de test edilmedi |
| `asistan/llm/` (LLM arayüzü + MockLLM) | Yazıldı | pytest |
| `asistan/llm/ollama.py` (Ollama istemcisi) | Yazıldı | pytest (httpx.MockTransport ile taklit); **gerçek Ollama ile test edilmedi** |
| `asistan/araclar/kayit.py` (araç kaydı + argüman doğrulama) | Yazıldı | pytest |
| `asistan/ajan.py` (araç döngüsü) | Yazıldı | pytest (MockLLM); **gerçek modelle test edilmedi** |
| `scripts/ollama_dene.py` (PC duman testi) | Yazıldı | Bulutta yalnızca "Ollama yok" yolu denendi; PC'de test edilmedi |
| `asistan/araclar/dosya.py` (7 dosya aracı) | Yazıldı | pytest 36 test (Linux; PDF/DOCX/XLSX gerçek dosyalarla); **Windows PC'de test edilmedi** (junction, gizli nitelik, cp1254, büyük/küçük harf yolları) |
| `asistan/araclar/notlar.py` (7 not/günlük aracı, SQLite) | Yazıldı | pytest 31 test (Linux; MockLLM ile döngü); **Windows PC'de ve gerçek modelle test edilmedi** |
| `asistan/araclar/ofis.py` (4 Word/Excel aracı) | Yazıldı | pytest 55 test (Linux; python-docx/openpyxl ile gerçek dosya yazıp okuyarak); **Windows PC'de, gerçek Excel/Word'de açılarak ve gerçek modelle test edilmedi** |
| `asistan/araclar/hesap.py` (5 hesap aracı) | Yazıldı | pytest 176 test (Linux; güvenlik + ~10,5 milyon rastgele ifadeyle tarama; MockLLM ile hata-düzeltme döngüsü); **gerçek modelle test edilmedi** (modelin kafadan hesap yerine aracı seçtiği ölçülmedi) |
| `asistan/ajan.py` onay akışı (`onay_gerekli`, `devam_et`, `iptal_et`) | Yazıldı | pytest (MockLLM); **gerçek modelle test edilmedi** (modelin red mesajından sonra tekrar denememesi ölçülmedi) |
| `asistan/web/` (FastAPI sunucu + Türkçe sohbet sayfası) | Yazıldı | pytest 51 test (TestClient + MockLLM: onay/red/iptal, CSRF, Host, yükleme); bulutta gerçek uvicorn + Chromium (Playwright) ile elle akış: okuma → onay kutusu → onayla → dosya taşındı, dosya seçme + sürükle-bırak, XSS denemesi çalışmadı, konsol hatası yok. `python -m asistan.web` Ollama yokken açıldı, durum satırı "Ollama'ya bağlanılamadı" gösterdi. **Windows PC'de, Edge/Chrome'da ve gerçek modelle test edilmedi** |
| `scripts/kurulum_yardimci.py` (kopyala+yedek, config.yaml, model adı, kontrol) | Yazıldı | pytest 33 test (Linux); bulutta uçtan uca: kopyala → venv → `pip install -r requirements.txt` → kontrol (Ollama yok → doğru HATA) → kurulu kopyadan `python -m asistan.web` açıldı, `/api/durum` cevap verdi → güncellemede yedek alındı, config korundu; kurulu kopyada pytest 465 geçti. **Windows PC'de test edilmedi** |
| `kur.bat`, `baslat.bat`, `scripts/kisayol_olustur.ps1` | Yazıldı | Sadece statik test (ASCII, CRLF, silme komutu yok, goto/call etiketleri tanımlı, atıf yapılan dosyalar var). **Bulutta çalıştırılamadı, Windows PC'de TEST EDİLMEDİ** (winget, `where`, `choice`, `for /f`, PowerShell kısayolu) |
| Model seçimi (`asistan/model_sec.py`, `scripts/model_sec.py`, `model_sec.bat`) | Yazıldı | pytest 50 test (sahte iyi/kötü/bozuk modeller: tam puan, ceza, yalıtım, rapor, config yedekli güncelleme, komut satırı onay yolları); bulutta sahte Ollama HTTP sunucusuyla uçtan uca (gerçek `OllamaLLM` üzerinden, `<think>` ayıklama, `/api/ps`, `--uygula` → yedek + config değişti). **Gerçek modellerle ve Windows PC'de test edilmedi; süreler ölçülmedi** |

| Uçtan uca senaryolar (`tests/test_senaryolar.py`) | Yazıldı | 8 senaryo testi geçti (30 sayfalık PDF artık `belge_ozetle` ile) + 1 bilinçli xfail (30 sayfayı `dosya_oku` ile okumak adım sınırına takılır). Sahte modelle; **gerçek modelle test edilmedi** (gerçek model aynı adımları seçmeyebilir) |
| `asistan/baglam.py` (geçmiş bütçesi + bağlam raporu), kısaltılmış araç tanımları, `baglam_token` ayarı, `scripts/baglam_raporu.py` | Yazıldı | pytest 23 yeni test (tanım boyutu ≤ 9.000 ve kritik ifadeler; bütçenin 4 aşaması, son tur korunur, yapı bütünlüğü, girdi değişmez; ajan ve web üzerinden 10 turluk uzun sohbet; num_ctx Ollama'ya gidiyor; rapor kararları ve betik logu değiştirmiyor); bütün eski testler (model_sec görevleri, senaryolar) kısaltılmış tanımlarla geçti. **Gerçek modelle ve PC'de test edilmedi**: kısaltılmış açıklamalarla gerçek modelin araç seçimi ve token sayıları ölçülmedi |
| `asistan/araclar/belge.py` (`belge_ozetle`) + `asistan/llm/olcum.py` (model çağrısı ölçümü) | Yazıldı | pytest 18 yeni test (parçalama: içerik kaybı yok, boyut, sayfa aralığı; 30 sayfa PDF'te 30 sayfanın hepsi son özete ulaştı; geveze modelde kademeli birleştirme bitti; odak/uzunluk; devamı; metinsiz PDF; izin dışı dosya modele gitmedi; ajan üzerinden tek adım; `llm` parametresi modele kapalı; Ollama sayaçları httpx.MockTransport ile loglandı, bağlam uyarısı). **Gerçek modelle ve PC'de test edilmedi; özet kalitesi ve süre ölçülmedi** |

Toplam: 571 pytest testi geçiyor + 1 bilinçli xfail (24 araç + web arayüz + kurulum yardımcısı + model seçimi + uçtan uca senaryolar) (Python 3.13, Linux bulut). Windows'ta hiç çalıştırılmadı.
