# NEXT_ACTIONS (öncelik sırasıyla)
1. ✅ (2026-12-06) Proje iskeleti: `asistan/` paketi, config doğrulama, yol güvenliği, yedek, işlem logu, MockLLM, pytest.
2. ✅ (2026-12-07) Ollama istemcisi + araç döngüsü (argüman doğrulama, hata düzeltme, adım/hata sınırı, metin içi tool-call yakalama). Gerçek modelle PC'de test edilmedi.
3. ✅ (2026-12-08) Dosya araçları (`asistan/araclar/dosya.py`): dosya_listele, dosya_ara, dosya_oku (txt/md/pdf/docx/xlsx), dosya_tasi, klasor_duzen_onerisi (önce öneri, onayla uygula), sil_istegi (= _silinecek klasörüne taşı). Taşımada hedef varsa ezme, yedek + log. Hepsi guvenli_yol() üzerinden. Windows PC'de test edilmedi.
4. ✅ (2026-12-09) Notlar (`asistan/araclar/notlar.py`, SQLite `D:\Asistan\veri\notlar.db`): not_ekle, notlari_ara, not_guncelle (eski hâl yedeklenir), not_arsivle (silme yok), gunluk_ozet, haftalik_ozet, notlari_disa_aktar (Markdown). `tum_araclar()` eklendi. Windows PC'de ve gerçek modelle test edilmedi.
5. ✅ (2026-12-10) Word/Excel (`asistan/araclar/ofis.py`): docx_olustur, docx_ozetle, xlsx_analiz (kesin istatistik + gruplama), xlsx_olustur (formül izin listesi, toplam satırı, ezme yok / yedekli üzerine yazma). xlsx_oku = mevcut dosya_oku. Windows/Excel/gerçek modelle test edilmedi.
6. ✅ (2026-12-11) Hesap araçları (`asistan/araclar/hesap.py`): hesapla (AST tabanlı güvenli değerlendirici, eval yok, Fraction ile tam aritmetik), birim_cevir, geometri, yuzde_hesapla (KDV dahil/hariç), tarih_hesapla (gün farkı, iş günü, gün ekleme). Gerçek modelle test edilmedi.
7. ✅ (2026-12-12) Web arayüz (`asistan/web/`): FastAPI, sadece 127.0.0.1; Türkçe tek sayfa (dış kaynak yok), Onayla/Reddet kutusu (dosyaya dokunan araçlar), sürükle-bırak yükleme (`D:\Asistana_Gelenler`), Host/Origin/oturum anahtarı ile CSRF ve DNS rebinding koruması. `py -m asistan.web config.yaml`. TestClient + MockLLM ve Chromium ile denendi; Windows PC'de ve gerçek modelle test edilmedi.
9. **SIRADAKİ:** Windows kurulumu: `kur.bat` (+ gerekirse PowerShell): Python 3.11+ ve Ollama var mı kontrol, `D:\Asistan`'a kopyala, venv + `pip install -r requirements.txt`, `config.yaml` oluştur (ezmeden), `ollama pull`, `baslat.bat` + masaüstü kısayolu; `docs/KURULUM.md` adım adım Türkçe. Bulutta .bat çalıştırılamaz: mantığın Python kısmı (`scripts/kurulum_yardimci.py`) pytest ile test edilecek, .bat'ler "PC'de test edilmedi".
8. Uzun süreli hafıza: kullanıcı hakkında kalıcı notlar (yerel), her sohbette bağlam olarak.
10. `scripts/model_sec.py`: kurulum günü 2-3 modeli Türkçe görev setinde ölçüp en iyisini seçen script.
11. Uçtan uca senaryo testleri (mock LLM ile): "D:\Belgeler'deki faturaları Excel'e dök", "bugünkü notlarımı özetle" vb.
12. (Küçük) xlsx_olustur ile üretilen dosyanın Windows Excel'de açılıp formüllerin doğru hesaplandığını PC'de elle kontrol et (KURULUM.md kontrol listesine eklenecek).
13. (Küçük) `_silinecek\_kayit.jsonl`'dan geri alma aracı (silinecekten_geri_al).
14. (Bonus) Koordinat dönüşümü (pyproj: WGS84 ↔ ITRF/UTM, TM 3°): pyproj Windows tekerleği kurulum boyutunu ~30 MB artırır; arayüzden sonra değerlendirilecek.
15. (Küçük) Resmi tatil listesiyle iş günü hesabı (şimdilik sadece Pazartesi-Cuma).
16. (Küçük) Sohbet geçmişini diske kaydet (`D:\Asistan\veri\sohbetler\`) ve sayfa yenilenince geri yükle; şimdilik sadece bellekte (en fazla 50 sohbet, modele son 40 mesaj).
17. (Küçük) Onay kutusunda araç adları ve parametreler Türkçe etiketle gösterilsin ("dosya_tasi" → "Dosya taşıma", "kaynak" → "Nereden").
18. (Küçük) Model yanıtı akış (stream) hâlinde gösterilsin; 7-8B modelde uzun cevaplar birkaç saniye sürebilir (ölçülmedi).
