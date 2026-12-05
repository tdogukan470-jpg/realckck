# PROJECT_STATUS
Başlangıç: 2026-12-06. Geliştirme: Claude, günlük zamanlanmış bulut oturumlarıyla (Doğukan askerde, Yılbaşına kadar).
Hedef: Doğukan döndüğünde Windows PC'sine (Lenovo LOQ, RTX 4050 6GB, 24GB RAM) tek komutla kurulan, çalışır durumda kişisel asistan.

## Teknik kararlar
- Python 3.11+, Ollama HTTP API (localhost:11434), tool-calling destekleyen model. Aday: qwen2.5:7b-instruct / qwen3:8b / llama3.1:8b — Türkçe ve tool-calling kalitesine göre seçilecek (bulutta Ollama modeli indirilemez; testler sahte LLM ile, model seçimi kurulum günü Doğukan'ın PC'sinde `scripts/model_sec.py` ile ölçülecek).
- Arayüz: FastAPI + tek HTML sayfa, sadece 127.0.0.1'e bağlanır.
- Güvenlik: araçlar sadece config'teki izinli klasörlerde çalışır; silme yok; üzerine yazmadan önce yedek; her işlem `logs/islem_gecmisi.jsonl`'a yazılır.
- Her şey `D:\Asistan` altında.

## Durum
- İskelet repo. Kod yok.
