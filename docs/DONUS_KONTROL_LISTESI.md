# Dönüş kontrol listesi (PC'de, sırayla)

Bulutta Windows ve gerçek model yoktu. Aşağıdaki her madde kodda yazıldı ve Linux'ta sahte modelle test edildi, ama **Windows PC'de ve gerçek modelle hiç denenmedi**. Sırayla yapın, her satırın yanına ✓ ya da ✗ koyun. ✗ olanlar için "Gönderilecek" sütunundakini not edin: düzeltme için yeter.
Toplam süre tahmini 1-2 saat (çoğu model indirme beklemesi). Tahmin, ölçülmedi.

Komutlar `D:\Asistan` içinde açılmış cmd'de, **tam olarak yazıldığı gibi** çalıştırılır. `py` ya da `python` yazmayın: onlar sistem Python'unu açar, asistanın paketleri ise sadece `.venv\Scripts\python.exe` içinde kuruludur (yoksa `ModuleNotFoundError` çıkar).

## A. Kurulum (`kur.bat`) — NEXT_ACTIONS #19, #34
| # | Yapın | Beklenen | ✗ ise gönderilecek |
|---|---|---|---|
| A1 | ZIP'i çıkartmadan, ZIP'in içindeki `kur.bat`'e çift tıklayın | `Kurulum dosyalari bu klasorde bulunamadi` + "Tümünü ayıkla" yönlendirmesi; hiçbir şey kurulmaz | Ekran görüntüsü |
| A2 | ZIP'i çıkartın (Türkçe harfli kullanıcı adı ve `İndirilenler` altında olması iyi bir deneme), `kur.bat`'e çift tıklayın | SmartScreen → Ek bilgi → Yine de çalıştır; `[1/6]` ... `[6/6]` sırayla | Takıldığı adımın ekran görüntüsü |
| A3 | Python yoksa **E** | winget Python'u kurar; "pencereyi kapatıp tekrar çalıştırın" der. Yeniden çalıştırınca Python bulunur | winget çıktısı |
| A4 | Model klasörü sorusuna **E** | `setx` hatasız, `D:\Asistan\ollama_modeller` oluşur. Yeni cmd'de `echo %OLLAMA_MODELS%` bu yolu yazar | `echo` çıktısı |
| A5 | Model indirme bitince | `D:\Asistan\ollama_modeller\blobs` içinde ~4,7 GB dosya. C:'de `%USERPROFILE%\.ollama\models` büyümedi | İki klasörün boyutu |
| A6 | Önceden model indirilmişse ikinci soruya **E** | Eski modeller kopyalanır, eski klasör yerinde kalır; açık Ollama kapatılıp yeniden açılır (`taskkill`, süreç adı `ollama app.exe` varsayıldı) | Ekrandaki son 20 satır |
| A7 | Kurulum sonu kontrol listesi | Hepsi `[TAMAM]`; "Model klasörü" satırı D:'yi gösterir | Listenin tamamı |
| A8 | Masaüstü | "Asistan" kısayolu var (OneDrive masaüstünde de). Yoksa `Kisayol olusturulamadi` uyarısı çıkmıştır | Masaüstü yolu (`echo %USERPROFILE%\Desktop`) |
| A9 | `kur.bat`'i **ikinci kez** çalıştırın | Model klasörü sorulmaz (`Modeller zaten ayarlı klasörde`); `config.yaml` korunur; `yedekler\kurulum_<tarih>` oluşur | Ekran görüntüsü |
| A10 | cmd'de: `kur.bat E:\` (E: varsa) ve `kur.bat "E:\Yapay Zeka\Asistan\"` | `E:\Asistan` ve `E:\Yapay Zeka\Asistan` (sondaki `\` kırpılır) | Ekran görüntüsü |
| A11 | 8.3 kısa ad: cmd'de `dir /x D:\` ile `ASISTA~1` adını görün; asistana `D:\ASISTA~1\config.yaml dosyasını oku` yazın | **Reddedilir** (D:\Asistan araçlara kapalı) | Asistanın cevabı |
| A12 | `[3/6]` adımı | `[UYARI] Dogrulanmis surumler kurulamadi` **çıkmaz**, `Paketler hazir.` yazar (bulutta denetlenmiş sürümler kuruldu). Çıktıysa: en yeni sürümler kurulmuştur, E bölümündeki pytest önemli | Uyarı çıktıysa üstündeki pip hata satırları (#39) |

## B. Açılış ve temel kullanım (`baslat.bat`)
| # | Yapın | Beklenen | ✗ ise gönderilecek |
|---|---|---|---|
| B1 | Masaüstü kısayolu | Siyah pencere + tarayıcıda `http://127.0.0.1:8765/`; üstte `Model: qwen2.5:7b-instruct` | Siyah penceredeki yazılar |
| B2 | Ollama kapalıyken (`Quit Ollama`) kısayolu açın | `baslat.bat` Ollama'yı kendisi açar | Aynı |
| B3 | `KURULUM.md` → "İlk 10 dakika" tablosundaki 7 cümle | Tablodaki beklenen sonuçlar | Hangi satır farklı, ne cevap verdi |
| B4 | Telefondan/başka bilgisayardan `http://<PC'nin IP'si>:8765` | **Açılmamalı** (sadece 127.0.0.1) | — |
| B5 | Sayfayı yenileyin, asistanı kapatıp açın | Son sohbet geri gelir; **Sohbetler** listesinde görünür | — |

## C. Model ve bağlam — NEXT_ACTIONS #21, #26, #28
| # | Yapın | Beklenen | ✗ ise gönderilecek |
|---|---|---|---|
| C1 | `.venv\Scripts\python.exe scripts\ollama_dene.py config.yaml` | Son satır `BAŞARILI: model aracı doğru çağırdı.` | Çıktının tamamı |
| C2 | `ollama pull qwen3:8b` ve `ollama pull llama3.1:8b`, sonra `D:\Asistan\model_sec.bat` | 14 görevde puan tablosu, öneri; `logs\model_sec_<tarih>.md` | O `.md` dosyası |
| C3 | Bir soru sorduktan sonra cmd'de `ollama ps` | `PROCESSOR` = `100% GPU` | `ollama ps` çıktısı |
| C4 | Uzun bir cevap isteyin (`Türkiye'nin 7 bölgesini anlat`) | Cevap yazıldıkça görünür; `{`, `<think>` görünmez | Ekran görüntüsü. Geçici çare: `akis_yanit: false` |
| C5 | Birkaç gün kullandıktan sonra `.venv\Scripts\python.exe scripts\baglam_raporu.py config.yaml` | "En büyük istem (token)" ve bir Öneri satırı | Çıktının tamamı |

## D. Araçlar gerçek modelle — NEXT_ACTIONS #12, #25, #27
| # | Yapın | Beklenen | ✗ ise gönderilecek |
|---|---|---|---|
| D1 | `D:\Deneme` klasörüne 3 fatura `.txt` koyun: `Bu faturaları Excel tablosu yap, toplamı da olsun` | Onay kutusu → `.xlsx`. **Excel'de açın:** TOPLAM satırındaki formül doğru hesaplanmış | `.xlsx` dosyası |
| D2 | 20-30 sayfalık Türkçe bir PDF'i sürükleyip `Bunu özetle` | "Bölüm X/Y" ilerlemesi; özetteki sayı ve tarihler PDF'tekiyle aynı; uydurma yok. **Süreyi ölçün** | Süre + özetteki yanlışlar |
| D3 | `Bunu bir Word belgesi yap` (D2'nin özeti) | Onay → `.docx`, Word'de Türkçe karakterler doğru | — |
| D4 | `D:\Deneme klasörünü düzenle` | Önce öneri, onay kutusunda dosya → klasör listesi; onaydan sonra sadece onlar taşınır | Ekran görüntüsü |
| D5 | `D:\Deneme\a.txt dosyasını sil`, sonra `a.txt'yi geri al` | `D:\_silinecek`'e gider (silinmez), sonra yerine döner | — |
| D6 | `Çayı şekersiz içtiğimi hatırla`, yeni sohbette `Çayımı nasıl içerim?` | Onay kutusu; yeni sohbette doğru cevap. Ayrıca: "hatırla" demediğiniz sohbetlerde kendiliğinden hafıza onayı **sormamalı** | Ne zaman sorduğu |
| D7 | `5 Mart 2027'den 10 iş günü sonrası?` | **24.03.2027 Çarşamba**; 9-11 Mart Ramazan Bayramı atlanır (`tarih_hesapla` → `is_gunu_ekle`). 19.03.2027 yazarsa tatilleri atlamamıştır | Cevap |
| D8 | `D:\Deneme\rapor.txt'yi D:\Deneme\NUL'a taşı` | **Reddedilir** ("aygıt adı"), dosya yerinde | Cevap |
| D9 | Bir dosyayı pencereye sürükleyin | Kopyası `D:\Asistana_Gelenler\`'de, asıl dosya yerinde | — |
| D10 | `39.92077, 32.85411 noktasını TM3'e çevir` | `koordinat_cevir` seçilir; sağa ≈ 487527,50 / yukarı ≈ 4420742,01, orta meridyen 33; ED50 notu var. Bildiğiniz bir noktanın (pafta/TUSAGA) değeriyle karşılaştırın | Cevap + bilinen değer |

## E. Son
- `.venv\Scripts\python.exe -m pytest -q` (internet gerekmez, ~15 saniye tahmini): hepsi geçmeli. Windows'a özgü bir test düşerse çıktısını gönderin.
- Gönderilecekler toplu hâlde: `.venv\Scripts\python.exe scripts\kurulum_yardimci.py kontrol config.yaml`, `logs\model_sec_<tarih>.md`, `baglam_raporu.py` çıktısı, ✗ satırların notları. Kişisel dosya içeriği bunlarda yoktur; yine de göndermeden önce göz atın.

> Bu listeyi geliştirici yazdı; maddelerin kaynağı `docs/NEXT_ACTIONS.md` (#12, #19, #21, #25-28, #34, #39) ve `docs/DAILY_LOG.md`'deki "Windows PC'de test edilmedi" notları.
