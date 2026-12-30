# Asistan — Doğukan'ın kişisel, offline yapay zeka asistanı

Sadece Doğukan'ın PC'sinde çalışan, internete veri göndermeyen kişisel asistan.
Beyin: **Ollama** üzerinden yerel bir dil modeli (RTX 4050 6 GB + 24 GB RAM → 7–8B, 4-bit model).
Üstüne yazılan "eller": dosya/klasör erişimi, Word, Excel, notlar, hesap makinesi, özet.

## Neler yapacak
- **Notlar / günlük:** "not al", "bugün ne yaptım", "bu haftanın özeti" — notlar yerel SQLite + Markdown.
- **Klasörler:** sadece izin verilen klasörlerde (varsayılan `D:\`) arama, listeleme, düzenleme önerisi, taşıma/yeniden adlandırma. **Silme yok** — silinecekler `_silinecek/` klasörüne taşınır; "geri al" denince asıl yerine geri konur (ezmeden, onaylı).
- **Word (.docx):** okuma, özet çıkarma, yeni belge yazma (dilekçe, rapor, tutanak).
- **Excel (.xlsx):** okuma, tablo analizi, formüllü tablo oluşturma.
- **Hesap:** kesin sonuç için hesaplar Python'da yapılır, model tahmin etmez: ifade hesabı (kesirli tam aritmetik), birim çevirme (dönüm, m², litre, kg, °C...), alan/hacim, yüzde/KDV, tarih farkı ve iş günü (hafta sonu + Türkiye resmi tatilleri düşülür; "10 iş günü sonra"). Koordinat dönüşümü: coğrafi ↔ UTM ↔ TM 3° (GRS80/ITRF96; ED50 yok), ek paket gerekmez.
- **PDF / metin özeti:** uzun belge parça parça özetlenir (`belge_ozetle`; gerçek modelle henüz denenmedi), "ne demek istediğimi anladın mı" tarzı serbest konuşma.
- Arayüz: tarayıcıda açılan yerel sohbet sayfası (`http://127.0.0.1:8765`), Türkçe; cevap yazıldıkça görünür (uzun belge özetinde "Bölüm X/Y" ilerlemesi); dosyalara dokunan her işlem için Onayla/Reddet kutusu, dosya sürükle-bırak; sohbetler `D:\Asistan\veri\sohbetler\`'e kaydedilir, sayfa yenilenince/yeniden açılınca geri gelir, eskiler "Sohbetler" listesinde (arşivleme = taşıma, silme yok). **Hafıza**: "bunu hatırla" dediğiniz kısa bilgiler (onayınızla) `D:\Asistan\veri\hafiza\`'ya yazılır ve her sohbette asistana hatırlatılır; "Hafıza" panelinden görülür, eklenir, unutturulur (arşiv, silme yok). Başlatma: masaüstündeki Asistan kısayolu (`baslat.bat`).

## Dürüst sınır
Yerel 8B model Claude seviyesinde değildir: uzun akıl yürütme, karmaşık kod ve ince Türkçe nüansta zayıf kalır.
Güçlü olduğu yer: belli, tekrar eden işler + araçlarla kesin işlem. Tasarım buna göre: model az düşünür, araçlar iş yapar.

## Kurulum (Doğukan döndüğünde)
ZIP'i indirip çıkart → **`kur.bat`**'e çift tıkla. Python/Ollama yoksa winget ile kurmayı teklif eder, `D:\Asistan`'a kopyalar, paketleri ve modeli indirir (C: doluysa modelleri `D:\Asistan\ollama_modeller`'e almayı sorar), masaüstüne "Asistan" kısayolu koyar. Sonra her gün kısayola çift tıkla (`baslat.bat`).
İsteğe bağlı: aday modelleri (`qwen2.5:7b-instruct`, `qwen3:8b`, `llama3.1:8b`) bu PC'de 14 Türkçe görevde ölçüp en iyisini seçmek için **`model_sec.bat`**.
İlk kez kuruyorsan önce `docs/KURULUM.md` → **"İlk 10 dakika"** (tek sayfa: kur, aç, 7 deneme cümlesi, 3 hızlı çare, geri bildirim). Ayrıntı ve sorun giderme yine `docs/KURULUM.md`. (`.bat` dosyaları Windows PC'de henüz test edilmedi.) Kurduktan sonra PC'de sırayla denenecekler: `docs/DONUS_KONTROL_LISTESI.md`.
