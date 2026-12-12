# Asistan — Doğukan'ın kişisel, offline yapay zeka asistanı

Sadece Doğukan'ın PC'sinde çalışan, internete veri göndermeyen kişisel asistan.
Beyin: **Ollama** üzerinden yerel bir dil modeli (RTX 4050 6 GB + 24 GB RAM → 7–8B, 4-bit model).
Üstüne yazılan "eller": dosya/klasör erişimi, Word, Excel, notlar, hesap makinesi, özet.

## Neler yapacak
- **Notlar / günlük:** "not al", "bugün ne yaptım", "bu haftanın özeti" — notlar yerel SQLite + Markdown.
- **Klasörler:** sadece izin verilen klasörlerde (varsayılan `D:\`) arama, listeleme, düzenleme önerisi, taşıma/yeniden adlandırma. **Silme yok** — silinecekler `_silinecek/` klasörüne taşınır.
- **Word (.docx):** okuma, özet çıkarma, yeni belge yazma (dilekçe, rapor, tutanak).
- **Excel (.xlsx):** okuma, tablo analizi, formüllü tablo oluşturma.
- **Hesap:** kesin sonuç için hesaplar Python'da yapılır, model tahmin etmez: ifade hesabı (kesirli tam aritmetik), birim çevirme (dönüm, m², litre, kg, °C...), alan/hacim, yüzde/KDV, tarih farkı. Koordinat dönüşümü henüz yok.
- **PDF / metin özeti**, "ne demek istediğimi anladın mı" tarzı serbest konuşma.
- Arayüz: tarayıcıda açılan yerel sohbet sayfası (`http://127.0.0.1:8765`), Türkçe; dosyalara dokunan her işlem için Onayla/Reddet kutusu, dosya sürükle-bırak. Başlatma: `py -m asistan.web config.yaml`.

## Dürüst sınır
Yerel 8B model Claude seviyesinde değildir: uzun akıl yürütme, karmaşık kod ve ince Türkçe nüansta zayıf kalır.
Güçlü olduğu yer: belli, tekrar eden işler + araçlarla kesin işlem. Tasarım buna göre: model az düşünür, araçlar iş yapar.

## Kurulum (Doğukan döndüğünde)
`docs/KURULUM.md` — tek `kur.bat` ile hedef: Ollama kur → modeli indir → `D:\Asistan` altına kur → çift tıkla başlat.
