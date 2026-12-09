# KURULUM (taslak — henüz tamamlanmadı)

> Durum: `kur.bat` henüz yazılmadı (NEXT_ACTIONS madde 9). Bu sayfa her oturumda güncellenecek.
> Aşağıdaki adımlar şu an sadece geliştirici testleri içindir ve **Windows PC'de denenmedi**.

## Şimdilik: testleri çalıştırmak
1. Python 3.11 veya üstü kur (python.org, kurulumda "Add python.exe to PATH" kutusunu işaretle).
2. Komut İstemi'ni (cmd) aç ve repo klasörüne geç:
   `cd /d D:\Asistan`
3. Bağımlılıkları kur:
   `py -m pip install -r requirements.txt`
4. Testleri çalıştır:
   `py -m pytest -q`

## Ayar dosyası
`config.ornek.yaml` dosyasını `config.yaml` adıyla kopyala. İzinli klasörleri buradan değiştirebilirsin.
Dosyayı Not Defteri ile düzenlerken **UTF-8** olarak kaydet (Türkçe karakterler için).
`sunucu_host` 127.0.0.1 dışında bir değer olursa asistan açılmaz (güvenlik kuralı).

## Ollama duman testi (kurulum günü, PC'de)
> Bu script bulutta çalıştırılamaz (model yok); **PC'de test edilmedi**.
1. Ollama'yı kur (ollama.com) ve modeli indir: `ollama pull qwen2.5:7b-instruct`
2. `D:\Asistan` içinde: `py scripts\ollama_dene.py config.yaml`
3. Beklenen son satır: `BAŞARILI: model aracı doğru çağırdı.`
   - `Ollama'ya bağlanılamadı` → Ollama açık değil (görev çubuğunda lama simgesi olmalı).
   - `yüklü değil` → yukarıdaki `ollama pull` komutunu çalıştır.
   - `BAŞARISIZ` → model araç çağırmada zayıf; `config.yaml`'da başka model dene.

## Verilerin yeri (bilgi)
- Notlar ve günlük: `D:\Asistan\veri\notlar.db` (tek dosya; yedeklemek için bu dosyayı kopyalamak yeterli).
- Notların Markdown dökümü: `D:\Asistan\veri\disa_aktarim\` (asistana "bu ayın notlarını dışa aktar" deyince oluşur).
- İşlem geçmişi: `D:\Asistan\logs\islem_gecmisi.jsonl`. Üzerine yazılan dosyaların yedekleri: `D:\Asistan\yedekler\`.
