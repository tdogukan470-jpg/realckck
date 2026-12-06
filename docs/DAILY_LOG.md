# DAILY_LOG

## 2026-12-06
- **Yapılan:** Proje iskeleti (NEXT_ACTIONS #1). `asistan/config.py` (config.yaml okuma, UTF-8 BOM desteği, 127.0.0.1 ve yerel Ollama zorunluluğu), `asistan/guvenlik.py` (izinli klasör denetimi, `..`/symlink kaçışı engeli, D:\Asistan'ın dosya araçlarına kapalı olması, ezmeyen yedekleme), `asistan/islem_log.py` (JSONL işlem geçmişi), `asistan/llm/` (LLM arayüzü + senaryolu MockLLM), `config.ornek.yaml`, `requirements.txt`, `pyproject.toml`, `docs/KURULUM.md` taslağı.
- **Test edilen:** `pytest` 45/45 geçti (Linux, Python 3.13). Windows yol kuralları `ntpath` ile simüle edildi (büyük/küçük harf, farklı sürücü, Türkçe karakter, düz bölü).
- **Başarısız / eksik:** Başarısız test yok. Windows PC'de hiçbir şey test edilmedi. Gerçek Ollama istemcisi henüz yok.
- **Sıradaki adım:** NEXT_ACTIONS #2 — Ollama HTTP istemcisi (httpx, /api/chat, tool-calling) + araç döngüsü (araç kaydı, argüman doğrulama, hatalı tool-call'da modele düzeltme mesajı, maksimum adım sınırı), MockLLM ile test.
