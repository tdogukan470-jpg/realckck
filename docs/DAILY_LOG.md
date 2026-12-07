# DAILY_LOG

## 2026-12-06
- **Yapılan:** Proje iskeleti (NEXT_ACTIONS #1). `asistan/config.py` (config.yaml okuma, UTF-8 BOM desteği, 127.0.0.1 ve yerel Ollama zorunluluğu), `asistan/guvenlik.py` (izinli klasör denetimi, `..`/symlink kaçışı engeli, D:\Asistan'ın dosya araçlarına kapalı olması, ezmeyen yedekleme), `asistan/islem_log.py` (JSONL işlem geçmişi), `asistan/llm/` (LLM arayüzü + senaryolu MockLLM), `config.ornek.yaml`, `requirements.txt`, `pyproject.toml`, `docs/KURULUM.md` taslağı.
- **Test edilen:** `pytest` 45/45 geçti (Linux, Python 3.13). Windows yol kuralları `ntpath` ile simüle edildi (büyük/küçük harf, farklı sürücü, Türkçe karakter, düz bölü).
- **Başarısız / eksik:** Başarısız test yok. Windows PC'de hiçbir şey test edilmedi. Gerçek Ollama istemcisi henüz yok.
- **Sıradaki adım:** NEXT_ACTIONS #2 — Ollama HTTP istemcisi (httpx, /api/chat, tool-calling) + araç döngüsü (araç kaydı, argüman doğrulama, hatalı tool-call'da modele düzeltme mesajı, maksimum adım sınırı), MockLLM ile test.

## 2026-12-07
- **Yapılan:** NEXT_ACTIONS #2. `asistan/llm/ollama.py` (Ollama /api/chat istemcisi: tool-calling, metin olarak gelen argümanları çözme, Türkçe hata mesajları — bağlantı yok/model yok/zaman aşımı/500, yerel olmayan adres reddi, /api/tags ile model listesi). `asistan/araclar/kayit.py` (Arac + AracKaydi, JSON şema ile argüman doğrulama ve güvenli tip düzeltme). `asistan/ajan.py` (araç döngüsü: hatalı çağrıda modele düzeltme mesajı, art arda 3 hata ve 8 adım sınırı, metin içine yazılmış tool-call yakalama, her çağrının işlem loguna yazılması, uzun sonuç kısaltma). `scripts/ollama_dene.py` (kurulum günü PC'de gerçek modelle duman testi). KURULUM.md'ye duman testi adımı eklendi.
- **Test edilen:** `pytest` 84/84 geçti (39 yeni; Linux, Python 3.13). Ollama yanıtları httpx.MockTransport ile, döngü MockLLM ile taklit edildi. İzin dışı klasör ve D:\Asistan'ın araçlara kapalı olması döngü üzerinden de doğrulandı. `ollama_dene.py` bulutta yalnızca "Ollama'ya bağlanılamadı" yolunda çalıştırıldı (çıkış kodu 1, beklenen).
- **Başarısız / eksik:** Başarısız test yok. Gerçek Ollama ve gerçek model ile hiçbir şey test edilmedi (PC'de test edilmedi). Henüz gerçek araç (dosya, not vb.) yok.
- **Sıradaki adım:** NEXT_ACTIONS #3 — dosya araçları (listele, ara, oku txt/md, taşı, _silinecek'e taşı, klasör düzen önerisi) guvenli_yol() + yedek + log ile.
