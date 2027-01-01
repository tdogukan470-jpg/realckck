# KURULUM (Windows, adım adım)

> **Durum (2027-01-01, otonom dönemin son oturumu):** Bütün özellikler yazıldı (son eklenen: koordinat dönüşümü); 1 Ocak'tan sonra kodda değişiklik yok. Python tarafı bulutta (Linux) 890 otomatik testle ve "ZIP indirmiş gibi" temiz bir kopyadan uçtan uca denendi: kurulum → yeni Python ortamı → `requirements.txt` → asistan sunucusu → sohbet → onay kutusu → dosya taşındı (sahte modelle). Döndüğünüzde PC'de elle denenecekler tek sayfada: [`DONUS_KONTROL_LISTESI.md`](DONUS_KONTROL_LISTESI.md).
> **`.bat` ve `.ps1` dosyaları Windows PC'de TEST EDİLMEDİ** (bulutta Windows yok). İlk kurulumda bir adım takılırsa aşağıdaki "Sorun çıkarsa" bölümüne bakın; `kur.bat`'i tekrar çalıştırmak güvenlidir.

## İlk 10 dakika (önce bunu okuyun)
Bu bölüm tek sayfalık özettir; ayrıntı aşağıdaki bölümlerde. Süreler **tahmindir** (ölçülmedi); model indirmesi internet hızına bağlı, ~5 GB.

**1. Kur (bir kez)**
1. GitHub'da repo sayfası → **Code → Download ZIP**. ZIP'e sağ tık → **Tümünü ayıkla**.
2. Çıkan klasörde **`kur.bat`**'e çift tıklayın. SmartScreen çıkarsa: **Ek bilgi → Yine de çalıştır**.
3. Sorulara cevap: Python/Ollama yoksa kurulsun mu → **E**. "Modeller D:\Asistan\ollama_modeller klasörüne indirilsin mi?" → C: doluysa **E**. Python yeni kurulduysa pencereyi kapatıp `kur.bat`'i **tekrar** çalıştırın.
4. Sonda kontrol listesi: hepsi `[TAMAM]` olmalı (`[UYARI]` sorun değil). `[HATA]` varsa aşağıdaki "Sorun çıkarsa" tablosu. `kur.bat`'i tekrar çalıştırmak her zaman güvenli (hiçbir şey silinmez, `config.yaml` ezilmez).

**2. Aç**
- Masaüstündeki **Asistan** kısayolu → tarayıcıda `http://127.0.0.1:8765/` açılır. Üstte `Model: qwen2.5:7b-instruct` yazmalı.
- Kapatmak: siyah pencereyi kapatın.

**3. Beş dakikalık deneme** (sırayla yazın; her biri ayrı bir parçayı dener)
| Yazın | Beklenen |
|---|---|
| `Merhaba, kendini tanıt.` | Türkçe kısa cevap, cevap yazıldıkça görünür. |
| `1234,5 ile 87'yi çarp.` | 107.401,5 (hesap Python'da yapılır). |
| `5 Mart 2027'den 3 iş günü sonrası hangi gün?` | 15.03.2027 Pazartesi (Ramazan Bayramı atlanır). |
| `Not al: deneme notu #test` | "Not eklendi" (onay sormaz). |
| `D:\ klasöründe neler var?` | D:'deki dosya ve klasörlerin listesi (sadece okur). Asistan varsayılan olarak sadece `D:\` içinde çalışır; Masaüstü (C:) izinli değildir, istenirse `config.yaml`'daki `izinli_klasorler`'e eklenir. |
| Bir PDF'i pencereye sürükleyip `Bunu özetle.` | "Bölüm X/Y" ilerlemesi, sonra özet. Uzun PDF'te birkaç dakika sürebilir. |
| `D:\deneme.txt dosyasını sil.` (önce `D:\`'de boş bir deneme.txt oluşturun) | Sarı **onay kutusu**. Onaylarsanız dosya `D:\_silinecek`'e taşınır (silinmez); `deneme.txt'yi geri al` ile geri gelir. |

Bir adım beklenenden farklıysa sorun değil: not alın (aşağıda "Geri bildirim").

**4. Garip davranırsa — üç hızlı çare**
- Cevap kesiliyor ya da `{`, `<think>` gibi işaretler görünüyor → `D:\Asistan\config.yaml`'da `akis_yanit: false`, asistanı kapatıp açın.
- Asistan araç kullanmıyor, kafadan cevap veriyor ya da İngilizce konuşuyor → `D:\Asistan\model_sec.bat` ile modelleri ölçün (aşağıda "Model seçimi").
- Çok yavaş → asistan açıkken cmd'de `ollama ps`: `PROCESSOR` sütunu `100% GPU` değilse model ekran kartına sığmıyor; `config.yaml`'da `baglam_token: 8192` olduğundan emin olun.

**5. Geri bildirim (ilk hafta, geliştiriciye iletmek için)**
`D:\Asistan` içinde cmd açıp şu üçünü çalıştırın ve çıktılarını kopyalayın (hiçbiri bir şey değiştirmez, internete bir şey göndermez):
```
.venv\Scripts\python.exe scripts\kurulum_yardimci.py kontrol config.yaml
.venv\Scripts\python.exe scripts\ollama_dene.py config.yaml
.venv\Scripts\python.exe scripts\baglam_raporu.py config.yaml
```
`model_sec.bat` çalıştırdıysanız `D:\Asistan\logs\model_sec_<tarih>.md` dosyası da çok işe yarar. Kişisel dosya içeriği bu çıktılarda yoktur; yine de göndermeden önce göz atın.

> Bu özetteki adımların hiçbiri Windows PC'de ve gerçek modelle **henüz denenmedi**; beklenen sonuçlar bulutta sahte modelle yapılan testlere dayanır.

## Gerekenler
- Windows 10/11, internet (sadece kurulum sırasında: Python paketleri ve model indirmek için ~5 GB).
- `D:` sürücüsü (yoksa aşağıdaki "D: sürücüsü yoksa" bölümü).
- Python ve Ollama kurulu değilse `kur.bat` bunları **winget** ile kurmayı teklif eder (E/H sorar).

## Kurulum (tek seferlik)
1. GitHub'dan repoyu indirin: **Code → Download ZIP**. ZIP'i bir yere **çıkartın** (sağ tık → Tümünü ayıkla). ZIP'in içinden çift tıklamayın, önce çıkartın.
2. Çıkan klasördeki **`kur.bat`** dosyasına çift tıklayın.
   - Windows "Bilgisayarınız korundu" (SmartScreen) derse: **Ek bilgi → Yine de çalıştır**.
3. `kur.bat` sırayla şunları yapar (her adım ekranda `[1/6]`...`[6/6]` diye görünür):
   1. **Python 3.11+** var mı bakar. Yoksa "winget ile kurulsun mu? E/H" sorar. Python kurulduktan sonra pencereyi kapatıp `kur.bat`'i **tekrar** çalıştırın (yeni PATH ancak yeni pencerede görünür).
   2. Dosyaları **`D:\Asistan`** klasörüne kopyalar ve `D:\Asistan\config.yaml` ayar dosyasını oluşturur (zaten varsa **dokunmaz**).
   3. `D:\Asistan\.venv` içinde ayrı bir Python ortamı kurar ve paketleri yükler (ilk seferde birkaç dakika). Önce bulutta test edilmiş sürümleri (`requirements-dogrulanmis.txt`) dener; kurulamazsa `[UYARI] Dogrulanmis surumler kurulamadi, en yeni surumler deneniyor...` yazar ve en yeni sürümlerle tekrar dener.
   4. **Ollama** var mı bakar; yoksa winget ile kurmayı teklif eder. Sonra **modellerin nereye ineceğini** sorar (aşağıdaki "Modeller C: yerine D: altına" bölümü). Ollama kapalıysa açar.
   5. Modeli indirir (`config.yaml`'daki `model`, varsayılan `qwen2.5:7b-instruct`, ~4,7 GB). İndirme yarıda kalırsa `kur.bat`'i tekrar çalıştırın; Ollama kaldığı yerden devam eder.
   6. Masaüstüne **"Asistan"** kısayolu koyar ve kontrol listesini yazdırır. Hepsi `[TAMAM]` olmalı (`[UYARI]` kurulumu durdurmaz).
4. Sonunda "Asistan şimdi açılsın mı? E/H" sorar.

## Modeller C: yerine D: altına (kurulumda sorulur)
Ollama modelleri normalde `C:\Users\<adınız>\.ollama\models` altına indirir; her model ~5 GB, üç aday modelle ~15 GB. C: doluysa modelleri `D:\Asistan\ollama_modeller` altına almak daha iyidir. `kur.bat` 4. adımda C: ve D: sürücülerindeki boş alanı yazar ve sorar:
```
Modeller D:\Asistan\ollama_modeller klasorune indirilsin mi? E=Evet H=Hayir
```
- **E** derseniz:
  1. `D:\Asistan\ollama_modeller` klasörü oluşturulur.
  2. `OLLAMA_MODELS` adlı **kullanıcı ortam değişkeni** bu klasöre ayarlanır (`setx`; yönetici izni gerekmez). Ollama bundan sonra modelleri hep buraya indirir ve buradan okur.
  3. Bilgisayarda daha önce indirilmiş model varsa ikinci kez sorar: `Eski modeller yeni klasore KOPYALANSIN mi?` E = kopyalanır (tekrar indirmek gerekmez; yarıda kalırsa `kur.bat`'i tekrar çalıştırın, kaldığı yerden devam eder). H = gerekirse yeniden indirilir. **Eski modeller silinmez**; C:'de yer açmak isterseniz kurulum bitip asistan çalıştıktan sonra `C:\Users\<adınız>\.ollama\models` klasörünü kendiniz silebilirsiniz.
  4. Ollama açıksa yeni klasörü görmesi için kapatılır ve hemen yeniden açılır.
- **H** derseniz hiçbir şey değişmez, modeller C:'ye iner.
- Değişken zaten ayarlıysa (ör. ikinci kurulumda) soru sorulmaz; `[TAMAM] Modeller zaten ayarlı klasörde` yazar. `kur.bat` değişken ayarlanmadan önce açılmış eski bir pencereden çalıştırılsa bile değeri o pencereye de verir (`OLLAMA_MODELS bu pencere icin de ayarlandi.`), böylece kurulumun açtığı Ollama da modelleri doğru klasörde arar. Asistanı `C:\Asistan`'a kuruyorsanız da sorulmaz.
- Kontrol listesinde `Model klasörü: ...` satırı modellerin nerede olduğunu ve o sürücüdeki boş alanı gösterir.
- Sonradan kontrol: yeni bir Komut İstemi açıp `echo %OLLAMA_MODELS%` yazın. Geri almak isterseniz: Başlat → "ortam değişkenleri" → **Hesabınız için ortam değişkenlerini düzenleyin** → `OLLAMA_MODELS` satırını kaldırın, sonra görev çubuğundaki lama simgesinden Ollama'yı kapatıp açın.

> Bu adım Windows PC'de **TEST EDİLMEDİ**. Python kısmı (karar, klasör, kopyalama) bulutta pytest ile test edildi; `setx`, `taskkill` ve Ollama'nın değişkeni gerçekten okuduğu PC'de denenmedi. İlk kurulumda kontrol: `ollama pull` bittikten sonra `D:\Asistan\ollama_modeller\blobs` klasöründe ~4,7 GB'lık dosya olmalı. Yoksa Ollama'yı görev çubuğundan kapatıp açın ve `kur.bat`'i tekrar çalıştırın.

## Model seçimi (kurulumdan sonra, bir kez, isteğe bağlı ama önerilir)
Varsayılan model `qwen2.5:7b-instruct`. Hangi modelin **bu bilgisayarda** Türkçe ve araç kullanmada en iyi olduğunu ölçmek için:
1. Diğer aday modelleri de indirin (her biri ~5 GB; Komut İstemi'nde):
   ```
   ollama pull qwen3:8b
   ollama pull llama3.1:8b
   ```
   İndirmediğiniz model ölçülmez, sadece "ATLANDI" yazar.
2. `D:\Asistan\model_sec.bat` dosyasına çift tıklayın. 14 sabit Türkçe görev (hesap, KDV, birim, tarih, iş günü, koordinat, not al/ara, dosya ara/oku, silme isteği, Excel oluştur/analiz, sohbet) her modelde çalıştırılır. Süre ölçülmedi; model başına birkaç dakika bekleyin (tahmin).
   - Görevler geçici bir klasörde çalışır: **sizin dosyalarınıza ve notlarınıza dokunulmaz.**
3. Sonunda puan tablosu ve öneri yazılır, ayrıntılı rapor `D:\Asistan\logs\model_sec_<tarih>.md` dosyasına kaydedilir.
   - Puan = araç doğru (40) + sonuç doğru (40) + Türkçe cevap (20); 3 puandan yakın modellerde hızlı olan önerilir.
   - "GPU'da" sütunu %100'den düşükse model ekran kartı belleğine (6 GB) sığmıyor, kısmen işlemcide çalışıyor demektir (yavaş).
4. Önerilen model şu ankinden farklıysa "config.yaml'daki model ... yapılsın mı? (e/h)" diye sorar. **e** derseniz `config.yaml` önce `D:\Asistan\yedekler\` altına yedeklenir, sonra sadece `model:` satırı değişir. Asistan açıksa kapatıp yeniden açın.
   - Sadece rapor için: `model_sec.bat --sorma`. Belirli modeller için: `model_sec.bat --modeller qwen3:8b,llama3.1:8b`.

> `model_sec.bat` Windows PC'de ve gerçek modellerle **TEST EDİLMEDİ**. Puanlama mantığı bulutta sahte modellerle ve sahte bir Ollama sunucusuyla test edildi.

## Her gün kullanım
- Masaüstündeki **Asistan** kısayoluna çift tıklayın (ya da `D:\Asistan\baslat.bat`).
- Siyah bir pencere açılır ve tarayıcı kendiliğinden `http://127.0.0.1:8765/` adresini açar. Açmazsa bu adresi elle yazın.
- Üst satırda `Model: ...` yazmalı. Kırmızı `Ollama'ya ulaşılamadı` görürseniz birkaç saniye bekleyip sayfayı yenileyin.
- Kapatmak için siyah pencereyi kapatın (ya da içinde `Ctrl+C`).

## Güncelleme
Yeni sürümü indirip çıkartın ve yine `kur.bat`'e çift tıklayın.
- `config.yaml`, notlar (`veri\`), loglar ve eski yedekler **değişmez**.
- Değişen her kod dosyasının eski hâli önce `D:\Asistan\yedekler\kurulum_<tarih_saat>\` altına yedeklenir. Hiçbir dosya silinmez.
- Paketler ve model zaten varsa hızlı geçer.

## D: sürücüsü yoksa (ya da başka yere kurmak için)
Komut İstemi'ni (cmd) açın, çıkarttığınız klasöre gidin ve hedefi yazın:
```
cd /d "%USERPROFILE%\Downloads\realckck-main"
kur.bat C:\Asistan
```
- Hedef `C:` ise asistanın dokunabileceği klasörler **bütün C:\ değil**, sadece `Belgeler`, `Masaüstü` ve `İndirilenler` olur (güvenlik için).
- Hedef `D:` / `E:` gibi ayrı bir sürücüyse o sürücünün tamamı (`D:\`) izinlidir; `D:\Asistan`'ın kendisi araçlara her zaman kapalıdır.
- İzinli klasörleri sonradan `config.yaml`'daki `izinli_klasorler` listesinden değiştirebilirsiniz.
- Sadece sürücü harfi verirseniz (`kur.bat E:\`) kurulum sürücünün köküne değil `E:\Asistan` klasörüne yapılır. Sondaki `\` önemli değil (`kur.bat C:\Asistan\` = `C:\Asistan`). Klasör adında boşluk varsa tırnak kullanın: `kur.bat "E:\Yapay Zeka\Asistan"`. (Windows PC'de test edilmedi.)

## Ayar dosyası (`D:\Asistan\config.yaml`)
- Not Defteri ile açın, değiştirin, **UTF-8** olarak kaydedin (Türkçe karakterler için).
- `sunucu_host` 127.0.0.1 dışında bir değer olursa asistan açılmaz (güvenlik kuralı). Asistan ağdaki başka cihazlardan açılamaz; bu bilerek böyle.
- `model` değiştirirseniz yeni modeli indirmek için `kur.bat`'i tekrar çalıştırın (ya da `ollama pull <model adı>`).
- Not ekleme/güncelleme/arşivleme onay sormaz. Bunların da sormasını isterseniz: `onaysiz_araclar: []`.
- `baglam_token` (varsayılan 8192): modelin bir seferde görebildiği metin miktarı. Aşağıdaki "Bağlam boyutu" bölümüne göre ayarlayın.
- `ek_tatiller`: iş günü hesabında resmi tatillere ek olarak tatil sayılacak günler (idari izin, köprü günü). Örnek: `ek_tatiller: ['2027-01-02', '2027-05-20']` (YIL-AY-GÜN). Yazmazsanız sadece resmi tatiller kullanılır.

## Bağlam boyutu (ilk hafta, bir kez)
Model her soruda talimatları, araç listesini ve sohbet geçmişini birlikte görür. Bunlar `baglam_token`'ı aşarsa Ollama baştaki talimatları **sessizce** atar ve asistan tuhaflaşır (Türkçe yerine İngilizce, kurallara uymama). Asistan geçmişi buna göre kendisi kırpar, ama doğru değeri ancak sizin bilgisayarınızda ölçebiliriz:
1. Asistanı birkaç gün normal kullanın (uzun bir PDF özetletin, birkaç dosya okutun, uzun bir sohbet yapın).
2. `D:\Asistan` içinde cmd açıp:
   ```
   .venv\Scripts\python.exe scripts\baglam_raporu.py config.yaml
   ```
   Bu sadece logu okur, hiçbir şeyi değiştirmez. "En büyük istem (token)" ve bir **Öneri** satırı yazar.
3. Öneri "Bağlam doluyor" derse `config.yaml`'da `baglam_token: 12288` yapın, asistanı kapatıp açın ve bir soru sorduktan sonra cmd'de `ollama ps` yazın: `PROCESSOR` sütunu `100% GPU` olmalı. `CPU` görünürse model ekran kartına sığmıyor demektir (yavaşlar); `8192`'ye geri dönün.
4. Raporu bana (geliştiriciye) iletirseniz "Karakter / token" değeriyle geçmiş bütçesini ölçüme göre ayarlarım (şimdilik tahmin).

> Bağlam ölçümü ve `baglam_raporu.py` gerçek Ollama ile **PC'de TEST EDİLMEDİ**; bulutta sahte log kayıtlarıyla test edildi.

## Kurulum kontrolü (elle)
`D:\Asistan` içinde cmd açıp:
```
.venv\Scripts\python.exe scripts\kurulum_yardimci.py kontrol config.yaml
```
Python sürümü, paketler, config.yaml, klasöre yazma, izinli klasörler, Ollama ve model tek tek `[TAMAM]/[UYARI]/[HATA]` olarak yazılır.

Daha ayrıntılı model testi (model araç çağırabiliyor mu):
```
.venv\Scripts\python.exe scripts\ollama_dene.py config.yaml
```
Beklenen son satır: `BAŞARILI: model aracı doğru çağırdı.` `BAŞARISIZ` ise model araç çağırmada zayıf; `config.yaml`'da başka model deneyin (örn. `qwen3:8b`, `llama3.1:8b`).

İsterseniz bütün otomatik testleri de PC'de çalıştırabilirsiniz (internet gerekmez; pytest kurulumla gelir):
```
.venv\Scripts\python.exe -m pytest -q
```

## Sorun çıkarsa
| Ekranda | Ne yapmalı |
|---|---|
| `Python 3.11 veya ustu bulunamadi` | E deyip winget ile kurun ya da python.org'dan kurun ("Add python.exe to PATH" işaretli). Sonra pencereyi kapatıp `kur.bat`'i tekrar çalıştırın. |
| `Kurulum dosyalari bu klasorde bulunamadi` | `kur.bat`'i ZIP'in içinden çalıştırdınız. ZIP'e sağ tık → **Tümünü ayıkla**, sonra çıkan klasördeki `kur.bat`. Hiçbir şey değişmemiştir. |
| `D: sürücüsü bu bilgisayarda yok` | Yukarıdaki "D: sürücüsü yoksa" bölümü. |
| `pip` hatası (paketler kurulamadı) | İnternet bağlantısını kontrol edip `kur.bat`'i tekrar çalıştırın. `[UYARI] Dogrulanmis surumler kurulamadi` görüp sonra her şey `[TAMAM]` ise sorun yok (en yeni sürümler kuruldu); yine de `D:\Asistan\.venv\Scripts\python.exe -m pytest -q` ile testleri çalıştırın. |
| `Ollama bulunamadi` | E deyip winget ile kurun ya da ollama.com/download. Sonra `kur.bat`'i tekrar çalıştırın. |
| `Ollama 30 saniyede acilmadi` | Bilgisayarı yeniden başlatın; görev çubuğunda lama simgesi görünmeli. Sonra `kur.bat`. |
| `Model klasoru degistirilemedi` | Kurulum devam eder, modeller C:'ye iner. D: dolu ya da yazılamıyor olabilir; yer açıp `kur.bat`'i tekrar çalıştırın. |
| Modeller D: seçildiği hâlde yine C:'ye iniyor | Görev çubuğundaki lama simgesine sağ tık → Quit Ollama; bilgisayarı yeniden başlatın; `kur.bat`'i tekrar çalıştırın. |
| Model indirme yarıda kaldı | `kur.bat`'i tekrar çalıştırın (kaldığı yerden devam eder). |
| `Kisayol olusturulamadi` | Önemli değil; `D:\Asistan\baslat.bat`'e sağ tık → Gönder → Masaüstü (kısayol oluştur). |
| Tarayıcıda sayfa açılmıyor | Siyah pencerede hata var mı bakın. Başka bir program 8765 portunu kullanıyorsa `config.yaml`'da `sunucu_port: 8766` yapın. |
| Asistan bir dosya adını reddediyor: "aygıt adı", "':' olamaz", "nokta ya da boşlukla bitemez" | Bilerek: `NUL`, `CON`, `COM1` gibi adlar Windows'ta aygıttır (`NUL`'a taşınan dosya yok olur), `:` gizli veri akışı oluşturur, sondaki nokta/boşluğu Windows siler. Başka bir ad isteyin (örnek: `nul.txt` ya da `con.docx` yerine `bos.txt`, `konsol.docx`). |
| Türkçe karakterler siyah pencerede bozuk | Sadece görünüm sorunu; tarayıcıdaki arayüz etkilenmez. |
| Cevap yazılırken kesiliyor, garip işaretler (`{`, `<think>`) görünüyor ya da asistan dosya işlemlerini hiç yapmıyor | `D:\Asistan\config.yaml`'ı Not Defteri ile açıp `akis_yanit: true` satırını `akis_yanit: false` yapın, asistanı kapatıp açın. Cevaplar yazıldıkça değil, bitince bir seferde gelir. |

## Kullanım notları
- Dosya taşıma, silme isteği (`_silinecek`'e taşıma), klasör düzenleme, Word/Excel oluşturma ve not dışa aktarma **her seferinde sarı bir onay kutusu** açar. "Onayla" demeden hiçbir dosyaya dokunulmaz. Onay beklerken yeni mesaj yazarsanız o işlem yapılmaz.
- Yanlışlıkla `_silinecek`'e giden bir dosyayı geri istemek için yazın: "Ödev Notları.txt'yi geri al". Asistan dosyayı asıl yerine koyar; orada aynı adlı yeni bir dosya varsa onu ezmez, geri geleni `_1` ekiyle koyar. `_silinecek` içinde neyin nereden geldiğini görmek için: "D:\_silinecek klasöründe neler var?".
- Klasör düzenlemede asistan önce bir **öneri** gösterir; onay kutusunda hangi dosyanın hangi alt klasöre gideceği tek tek listelenir. Sadece o listedeki dosyalar taşınır: öneriden sonra klasöre gelen ya da bu arada değişen dosyalara dokunulmaz. Öneri 24 saat geçerlidir. (Öneriler `D:\Asistan\veri\oneriler\` altında saklanır.)
- Pencereye dosya sürüklerseniz (ya da 📎), dosyanın **kopyası** `D:\Asistana_Gelenler\` klasörüne konur ve yolu mesaja eklenir. Asıl dosyanıza dokunulmaz. En fazla 50 MB.
- Cevap yazıldıkça ekranda görünür. Araç çalışırken altta "Çalışıyor: …" satırı, uzun bir belge özetlenirken "rapor.pdf özetleniyor: Bölüm 3/12" gibi ilerleme görünür (uzun belgede birkaç dakika sürebilir — TAHMİN, ölçülmedi). Bu sırada pencereyi kapatmayın; sekmeyi kapatırsanız iş arka planda biter ve sohbete kaydedilir. (Gerçek modelle PC'de test edilmedi.)
- Sohbetler `D:\Asistan\veri\sohbetler\` altına kaydedilir. Sayfayı yenilerseniz ya da asistanı kapatıp açarsanız son sohbet geri gelir; eski sohbetler sağ üstteki **Sohbetler** düğmesinde. **Arşivle** sohbeti listeden kaldırır ama silmez: dosyaları `D:\Asistan\veri\sohbetler\arsiv\` klasörüne taşınır. Onay beklerken asistan kapanırsa o işlem yapılmaz (açılınca sohbette not görünür). (Windows PC'de test edilmedi.)
- **Tarih ve iş günü:** "15 Mart ile 30 Nisan arası kaç iş günü?", "Bugünden 10 iş günü sonrası hangi gün?", "2027 resmi tatilleri neler?" gibi sorularda hafta sonları ve Türkiye resmi tatilleri (Yılbaşı, 23 Nisan, 1 Mayıs, 19 Mayıs, 15 Temmuz, 30 Ağustos, 29 Ekim, Ramazan ve Kurban Bayramı) düşülür. Arifeler ve 28 Ekim yarım gün olduğu için iş günü sayılır, cevapta ayrıca belirtilir. Bayram tarihleri 2024-2027 için Diyanet takvimiyle aynı; **2028-2030 tahmini** (±1 gün olabilir, cevapta uyarı çıkar), 2031 ve sonrası için sadece sabit tatiller düşülür. Hükümetin sonradan verdiği idari izinler otomatik bilinmez: `config.yaml`'da `ek_tatiller` ile ekleyin. (Gerçek modelle test edilmedi.)
- **Koordinat dönüşümü:** "39.92077, 32.85411 noktasını TM3'e çevir", "UTM 36'da sağa 487532.49 yukarı 4418973.71 nerede?", "Bu UTM 35 koordinatını TM3 30'a çevir" gibi. Coğrafi (ondalık derece) ↔ UTM (6°, k0=0,9996) ↔ TM 3° (orta meridyen 27, 30, 33, 36, 39, 42, 45; k0=1); sağa öteleme 500.000 m. Elipsoit GRS80 (ITRF96 / TUSAGA-Aktif), WGS84 ile fark 1 mm'nin altında. Dilim verilmezse boylamdan seçilir. Türkiye'deki alışkanlıkla **Y = sağa (doğu), X = yukarı (kuzey)**; asistan karışmasın diye bunlara "sağa" ve "yukarı" der. Derece-dakika-saniyeyi önce ondalığa çevirtin ("39°55'14\" kaç derece?" → `hesapla`). **ED50 (eski paftalar) desteklenmez** (ED50 ile ~100-200 m fark olur; asistan bunu her sonuçta yazar), güney yarım küre de yok. Ek paket gerekmez (pyproj kurulmaz). Hesap bulutta pyproj/EPSG (TUREF TM27-TM45, WGS84 UTM) ile mm altı aynı; gerçek modelin aracı doğru seçmesi **PC'de test edilmedi.**
- **Hafıza:** Asistanın her sohbette bilmesini istediğiniz kısa bilgiler için yazın: "Çayı şekersiz içtiğimi hatırla". Asistan bunu kendiliğinden yazmaz; her seferinde onay kutusu açılır ("Şu bilgi kalıcı hafızaya yazılacak…"). Sağ üstteki **Hafıza** düğmesi listeyi gösterir; oradan kendiniz de ekleyebilir, **Unut** ile kaldırabilirsiniz. Unutulan bilgi silinmez, "Arşiv" altına gider ve **Geri al** ile geri gelir. Sohbette "3 numaralı bilgiyi unut" da diyebilirsiniz (onay sorulur). Bir bilgi en fazla 300 karakter, en fazla 100 bilgi; çoksa en yenileri modele gider. Dosya: `D:\Asistan\veri\hafiza\hafiza.jsonl` (sadece eklenir; Not Defteri ile okunabilir, elle düzenlemeyin). Şifre gibi gizli bilgileri hafızaya yazdırmayın: her mesajda modele gider (model yerelde çalışır, internete gitmez). (Windows PC'de ve gerçek modelle test edilmedi.)

## Verilerin yeri (bilgi)
- Notlar ve günlük: `D:\Asistan\veri\notlar.db` (tek dosya; yedeklemek için bu dosyayı kopyalamak yeterli).
- Notların Markdown dökümü: `D:\Asistan\veri\disa_aktarim\`.
- Arayüze sürüklenen dosyaların kopyaları: `D:\Asistana_Gelenler\` (`config.yaml`'da `yukleme_klasoru`). Yarım kalan yüklemeler: `D:\Asistan\veri\gecici\*.yarim` (elle silinebilir).
- İşlem geçmişi: `D:\Asistan\logs\islem_gecmisi.jsonl` (kurulumlar da `kurulum:kopyala` olarak yazılır).
  Her model çağrısı da buraya `"islem": "llm_cagrisi"` satırı olarak yazılır: `prompt_eval_count` modele giden gerçek token sayısıdır. Bir satırda `baglam_uyarisi` görürseniz model bağlamı (varsayılan 8192 token) dolmuş demektir; uzun sohbetlerde "Yeni sohbet" açın ya da belgeyi `belge_ozetle` ile özetletin.
- Üzerine yazılan dosyaların yedekleri: `D:\Asistan\yedekler\` (kurulum güncellemelerinin yedekleri `yedekler\kurulum_<tarih>\`).
- Python ortamı: `D:\Asistan\.venv\`. Modeller: kurulumda E dediyseniz `D:\Asistan\ollama_modeller\`, yoksa Ollama'nın kendi klasörü `%USERPROFILE%\.ollama\models` (bkz. "Modeller C: yerine D: altına"). Asistanın dosya araçları `D:\Asistan` altına hiç dokunamaz; model klasörü de buna dahil.
