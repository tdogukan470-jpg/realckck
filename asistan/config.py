"""config.yaml okuma ve doğrulama.

Güvenlik kuralları burada zorlanır:
- sunucu_host sadece 127.0.0.1 olabilir (başka değer -> AyarHatasi).
- ollama_url sadece yerel adres olabilir (kullanıcı verisi internete gitmesin).
- kok_dizin (D:\\Asistan) dosya araçlarına her zaman kapalıdır.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import yaml

IZINLI_HOSTLAR = {"127.0.0.1"}
# Değişiklik yapan ama sadece asistanın kendi not veritabanına dokunan, geri alınabilir araçlar.
# Bunlar arayüzde onay sormaz; dosyalara dokunan araçlar (taşı, sil isteği, Word/Excel yaz...) her zaman sorar.
VARSAYILAN_ONAYSIZ = ("not_ekle", "not_guncelle", "not_arsivle")
YEREL_OLLAMA_HOSTLARI = {"127.0.0.1", "localhost", "::1"}


class AyarHatasi(ValueError):
    """config.yaml geçersiz ya da güvenlik kuralını çiğniyor."""


@dataclass(frozen=True)
class Ayarlar:
    kok_dizin: Path
    izinli_klasorler: tuple[Path, ...]
    model: str = "qwen2.5:7b-instruct"
    ollama_url: str = "http://127.0.0.1:11434"
    sunucu_host: str = "127.0.0.1"
    sunucu_port: int = 8765
    silinecek_klasor_adi: str = "_silinecek"
    yasakli_klasorler: tuple[Path, ...] = field(default=())
    onaysiz_araclar: tuple[str, ...] = VARSAYILAN_ONAYSIZ
    # Arayüze sürüklenen dosyalar buraya kopyalanır. None: ilk izinli klasör + "Asistana_Gelenler".
    yukleme_klasoru_ayari: Path | None = None
    # Ollama num_ctx (modelin bağlam penceresi, token). 8192: 6 GB VRAM'de 7-8B model için makul (TAHMİN,
    # PC'de ölçülecek). Büyütmek VRAM kullanımını artırır; GPU'ya sığmazsa model yavaşlar.
    baglam_token: int = 8192
    # Model cevabı arayüzde yazıldıkça gösterilsin mi (Ollama stream=true). False: cevap bitince bir
    # seferde gelir (araç/ilerleme satırları yine görünür). Gerçek Ollama'da araçlı akış sorun
    # çıkarırsa kapatmak için. PC'de test EDİLMEDİ.
    akis_yanit: bool = True
    # tarih_hesapla iş günü hesabında resmi tatillere ek olarak düşülecek günler (idari izin, köprü günü,
    # tahmini dini bayram tarihinin düzeltmesi gibi). Örn. ['2027-01-02'].
    ek_tatiller: tuple[date, ...] = ()

    @property
    def log_dizini(self) -> Path:
        return self.kok_dizin / "logs"

    @property
    def islem_log_dosyasi(self) -> Path:
        return self.log_dizini / "islem_gecmisi.jsonl"

    @property
    def yedek_dizini(self) -> Path:
        return self.kok_dizin / "yedekler"

    @property
    def veri_dizini(self) -> Path:
        return self.kok_dizin / "veri"

    @property
    def yukleme_klasoru(self) -> Path:
        if self.yukleme_klasoru_ayari is not None:
            return self.yukleme_klasoru_ayari
        return self.izinli_klasorler[0] / "Asistana_Gelenler"


def _yol_listesi(deger, ad: str) -> tuple[Path, ...]:
    if deger is None:
        return ()
    if isinstance(deger, str):
        deger = [deger]
    if not isinstance(deger, list) or not all(isinstance(x, str) and x.strip() for x in deger):
        raise AyarHatasi(f"'{ad}' bir klasör yolu listesi olmalı.")
    return tuple(Path(x) for x in deger)


def ayarlari_dogrula(ham: dict) -> Ayarlar:
    if not isinstance(ham, dict):
        raise AyarHatasi("config.yaml bir sözlük (anahtar: değer) olmalı.")

    kok = ham.get("kok_dizin")
    if not isinstance(kok, str) or not kok.strip():
        raise AyarHatasi("'kok_dizin' zorunlu (örnek: 'D:\\Asistan').")
    kok_dizin = Path(kok)

    izinli = _yol_listesi(ham.get("izinli_klasorler"), "izinli_klasorler")
    if not izinli:
        raise AyarHatasi("'izinli_klasorler' en az bir klasör içermeli.")

    host = str(ham.get("sunucu_host", "127.0.0.1"))
    if host not in IZINLI_HOSTLAR:
        raise AyarHatasi(
            f"sunucu_host '{host}' olamaz. Güvenlik kuralı: sunucu sadece 127.0.0.1'e bağlanır."
        )

    port = ham.get("sunucu_port", 8765)
    if not isinstance(port, int) or not (1024 <= port <= 65535):
        raise AyarHatasi("'sunucu_port' 1024-65535 arası bir tam sayı olmalı.")

    ollama_url = str(ham.get("ollama_url", "http://127.0.0.1:11434"))
    if urlparse(ollama_url).hostname not in YEREL_OLLAMA_HOSTLARI:
        raise AyarHatasi(
            f"ollama_url '{ollama_url}' yerel değil. Kullanıcı verisi internete gönderilmez."
        )

    model = ham.get("model", "qwen2.5:7b-instruct")
    if not isinstance(model, str) or not model.strip():
        raise AyarHatasi("'model' boş olamaz.")

    yasakli = _yol_listesi(ham.get("yasakli_klasorler"), "yasakli_klasorler")
    # Asistanın kendi klasörü (kod, log, yedek, notlar) dosya araçlarına daima kapalı.
    yasakli = (kok_dizin,) + tuple(y for y in yasakli if y != kok_dizin)

    onaysiz = ham.get("onaysiz_araclar", list(VARSAYILAN_ONAYSIZ))
    if onaysiz is None:
        onaysiz = []
    if not isinstance(onaysiz, list) or not all(isinstance(x, str) for x in onaysiz):
        raise AyarHatasi("'onaysiz_araclar' araç adı listesi olmalı (örn. ['not_ekle']).")

    yukleme = ham.get("yukleme_klasoru")
    if yukleme is not None and (not isinstance(yukleme, str) or not yukleme.strip()):
        raise AyarHatasi("'yukleme_klasoru' bir klasör yolu olmalı.")

    baglam = ham.get("baglam_token", 8192)
    if not isinstance(baglam, int) or isinstance(baglam, bool) or not (2048 <= baglam <= 32768):
        raise AyarHatasi("'baglam_token' 2048-32768 arası bir tam sayı olmalı (örn. 8192 ya da 12288).")

    akis_yanit = ham.get("akis_yanit", True)
    if not isinstance(akis_yanit, bool):
        raise AyarHatasi("'akis_yanit' true ya da false olmalı.")

    ek_tatiller = _ek_tatiller(ham.get("ek_tatiller"))

    return Ayarlar(
        kok_dizin=kok_dizin,
        izinli_klasorler=izinli,
        model=model,
        ollama_url=ollama_url,
        sunucu_host=host,
        sunucu_port=port,
        yasakli_klasorler=yasakli,
        onaysiz_araclar=tuple(onaysiz),
        yukleme_klasoru_ayari=Path(yukleme) if yukleme else None,
        baglam_token=baglam,
        akis_yanit=akis_yanit,
        ek_tatiller=ek_tatiller,
    )


def _ek_tatiller(deger) -> tuple[date, ...]:
    hata = "'ek_tatiller' tarih listesi olmalı, örn. ['2027-01-02', '2027-05-20'] (YYYY-AA-GG)."
    if deger is None:
        return ()
    if not isinstance(deger, list):
        raise AyarHatasi(hata)
    sonuc = []
    for x in deger:
        if isinstance(x, date):  # YAML tırnaksız tarihi date olarak okur
            sonuc.append(x)
            continue
        if not isinstance(x, str):
            raise AyarHatasi(hata)
        try:
            sonuc.append(date.fromisoformat(x.strip()))
        except ValueError:
            raise AyarHatasi(f"{hata} Okunamayan: {x!r}") from None
    if len(sonuc) > 500:
        raise AyarHatasi("'ek_tatiller' en fazla 500 tarih içerebilir.")
    return tuple(sorted(set(sonuc)))


def ayarlari_yukle(yol: str | Path) -> Ayarlar:
    yol = Path(yol)
    if not yol.is_file():
        raise AyarHatasi(f"Ayar dosyası bulunamadı: {yol}")
    # utf-8-sig: Not Defteri'nin eklediği BOM'u da kabul eder.
    with open(yol, encoding="utf-8-sig") as f:
        try:
            ham = yaml.safe_load(f)
        except yaml.YAMLError as e:
            raise AyarHatasi(f"config.yaml okunamadı: {e}") from e
    return ayarlari_dogrula(ham)
