# PROJECT_STATUS
Başlangıç: 2026-12-06. Geliştirme: Claude, günlük zamanlanmış bulut oturumlarıyla (Doğukan askerde, Yılbaşına kadar).
Hedef: Doğukan döndüğünde Windows PC'sine (Lenovo LOQ, RTX 4050 6GB, 24GB RAM) tek komutla kurulan, çalışır durumda kişisel asistan.

## Teknik kararlar
- Python 3.11+, Ollama HTTP API (localhost:11434), tool-calling destekleyen model. Aday: qwen2.5:7b-instruct / qwen3:8b / llama3.1:8b — Türkçe ve tool-calling kalitesine göre seçilecek (bulutta Ollama modeli indirilemez; testler sahte LLM ile, model seçimi kurulum günü Doğukan'ın PC'sinde `scripts/model_sec.py` ile ölçülecek).
- Arayüz: FastAPI + tek HTML sayfa, sadece 127.0.0.1'e bağlanır.
- Güvenlik: araçlar sadece config'teki izinli klasörlerde çalışır; silme yok; üzerine yazmadan önce yedek; her işlem `logs/islem_gecmisi.jsonl`'a yazılır.
- Her şey `D:\Asistan` altında.

## Güvenlik kararları (2026-12-06)
- `kok_dizin` (D:\Asistan) izinli klasörün (D:\) içinde olsa bile dosya araçlarına **her zaman kapalı** (asistan kendi kodunu/logunu/yedeğini değiştiremesin).
- Göreli yollar reddedilir; yollar `resolve()` ile çözülür, `..` ve kısayol (symlink) ile dışarı kaçış engellenir. Windows karşılaştırması büyük/küçük harf duyarsız (`os.path.normcase`).
- `ollama_url` sadece 127.0.0.1/localhost/::1 olabilir; `sunucu_host` sadece 127.0.0.1.
- Yedekler `D:\Asistan\yedekler\YYYY-MM-DD\SSDDss_ad.uzanti`, asla ezilmez (_1, _2 eki).

## Durum (2026-12-06 sonu)
| Bileşen | Durum | Test |
|---|---|---|
| `asistan/config.py` (config.yaml okuma + doğrulama) | Yazıldı | pytest (Linux), PC'de test edilmedi |
| `asistan/guvenlik.py` (yol denetimi, yedekleme) | Yazıldı | pytest (Linux + ntpath ile Windows kuralları), PC'de test edilmedi |
| `asistan/islem_log.py` (JSONL işlem kaydı) | Yazıldı | pytest (Linux), PC'de test edilmedi |
| `asistan/llm/` (LLM arayüzü + MockLLM) | Yazıldı | pytest; gerçek Ollama istemcisi YOK |
| Ollama istemcisi, araç döngüsü, araçlar, arayüz, kur.bat | Yok | — |

Toplam: 45 pytest testi geçiyor (Python 3.13, Linux bulut). Windows'ta hiç çalıştırılmadı.
