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

## Araç döngüsü kararları (2026-12-07)
- Ollama `/api/chat`, `stream=false`, `temperature=0.2`, `num_ctx=8192` (6 GB VRAM için tahmini makul değer, ölçülmedi). `trust_env=False`: sistem proxy'si yerel isteği yönlendirmesin. Yerel olmayan adres istemcide de reddedilir.
- Araç argümanları çağrıdan önce JSON şemasına göre doğrulanır (zorunlu/bilinmeyen/tip/enum); "5" → 5, "3,5" → 3.5 gibi güvenli düzeltmeler yapılır.
- Hata (bilinmeyen araç, hatalı argüman, izin hatası, araç istisnası) modele Türkçe mesajla döner; art arda 3 tur hata → dur. En fazla 8 adım; aşılırsa araçsız özet istenir.
- Küçük modellerin metin olarak yazdığı araç çağrıları (```json``` / `<tool_call>`) yakalanır; yanlış pozitif olmasın diye metnin tamamı çağrı olmalı ve araç kayıtlı olmalı.
- Araç sonucu modele en fazla 6000 karakter gönderilir (bağlam taşmasın).
- Her araç çağrısı `arac:<ad>` olarak işlem loguna yazılır.

## Durum (2026-12-07 sonu)
| Bileşen | Durum | Test |
|---|---|---|
| `asistan/config.py` (config.yaml okuma + doğrulama) | Yazıldı | pytest (Linux), PC'de test edilmedi |
| `asistan/guvenlik.py` (yol denetimi, yedekleme) | Yazıldı | pytest (Linux + ntpath ile Windows kuralları), PC'de test edilmedi |
| `asistan/islem_log.py` (JSONL işlem kaydı) | Yazıldı | pytest (Linux), PC'de test edilmedi |
| `asistan/llm/` (LLM arayüzü + MockLLM) | Yazıldı | pytest |
| `asistan/llm/ollama.py` (Ollama istemcisi) | Yazıldı | pytest (httpx.MockTransport ile taklit); **gerçek Ollama ile test edilmedi** |
| `asistan/araclar/kayit.py` (araç kaydı + argüman doğrulama) | Yazıldı | pytest |
| `asistan/ajan.py` (araç döngüsü) | Yazıldı | pytest (MockLLM); **gerçek modelle test edilmedi** |
| `scripts/ollama_dene.py` (PC duman testi) | Yazıldı | Bulutta yalnızca "Ollama yok" yolu denendi; PC'de test edilmedi |
| Gerçek araçlar (dosya, not, Word, Excel, hesap), arayüz, kur.bat | Yok | — |

Toplam: 84 pytest testi geçiyor (Python 3.13, Linux bulut). Windows'ta hiç çalıştırılmadı.
