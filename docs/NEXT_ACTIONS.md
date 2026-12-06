# NEXT_ACTIONS (öncelik sırasıyla)
1. ✅ (2026-12-06) Proje iskeleti: `asistan/` paketi, config doğrulama, yol güvenliği, yedek, işlem logu, MockLLM, pytest.
2. **SIRADAKİ:** Ollama istemcisi + tool-calling döngüsü (araç çağır → sonucu modele ver → cevap). Model tool-calling'de hata yaparsa yeniden deneme/düzeltme.
3. Araçlar: dosya_listele, dosya_ara, dosya_oku (txt/md/pdf/docx/xlsx), dosya_tasi, klasor_duzen_onerisi (önce öneri, onayla uygula).
4. Notlar: not_ekle, notlari_ara, gunluk_ozet, haftalik_ozet (SQLite + Markdown dışa aktarım).
5. Word: docx_olustur, docx_ozetle. Excel: xlsx_oku, xlsx_analiz, xlsx_olustur (formüllerle).
6. Hesap aracı: güvenli Python ifade değerlendirici + birim/alan/hacim yardımcıları; koordinat dönüşümleri (pyproj) bonus.
7. Web arayüz (Türkçe, sohbet + dosya sürükle-bırak + onay butonları).
8. Uzun süreli hafıza: kullanıcı hakkında kalıcı notlar (yerel), her sohbette bağlam olarak.
9. Windows kurulumu: `kur.bat` / PowerShell, masaüstü kısayolu, `docs/KURULUM.md` adım adım Türkçe.
10. `scripts/model_sec.py`: kurulum günü 2-3 modeli Türkçe görev setinde ölçüp en iyisini seçen script.
11. Uçtan uca senaryo testleri (mock LLM ile): "D:\Belgeler'deki faturaları Excel'e dök", "bugünkü notlarımı özetle" vb.
