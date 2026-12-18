"""Araç kaydı: her araç bir ad, açıklama, JSON-şema parametreleri ve bir Python fonksiyonudur.

Fonksiyon imzası: fonk(ayarlar, **argumanlar) -> sonuç (JSON'a çevrilebilir)
Argümanlar çağrıdan ÖNCE şemaya göre doğrulanır; hatalar modele düzeltme mesajı olarak döner.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

_TIPLER: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "array": (list,),
    "object": (dict,),
}


class ArgumanHatasi(ValueError):
    """Modelin verdiği argümanlar şemaya uymuyor."""


@dataclass
class Arac:
    ad: str
    aciklama: str
    fonksiyon: Callable[..., Any]
    parametreler: dict = field(default_factory=lambda: {"type": "object", "properties": {}})
    # Dosya taşıma gibi değişiklik yapan araçlar True: arayüz ileride onay isteyecek.
    degistirir: bool = False
    # True ise fonksiyon `llm=` anahtar argümanıyla çağrılır (ajan kendi modelini verir).
    # Model bu parametreyi göremez/veremez: şemada yoktur, verirse "bilinmeyen parametre" hatası alır.
    llm_gerekir: bool = False
    # Onay kutusu için önizleme: fonk(ayarlar, dogrulanmis_argumanlar) -> {"baslik", "satirlar", "fazlasi"}.
    # Hiçbir şeye dokunmamalı. Kullanıcı "ne olacak"ı argümanlardan değil buradan görür.
    onizleme: Callable[..., Any] | None = None

    def ollama_tanimi(self) -> dict:
        """Modele giden tanım. Bu metin HER ajan çağrısında bağlama girer (24 araçta ~7.000 karakter):
        açıklamalar kısa tutulur, ayrıntı (izinli fonksiyonlar, birimler, eksik ölçü) hata mesajında verilir."""
        parametreler = self.parametreler
        if "required" in parametreler and not parametreler["required"]:
            parametreler = {k: v for k, v in parametreler.items() if k != "required"}
        return {
            "type": "function",
            "function": {
                "name": self.ad,
                "description": self.aciklama,
                "parameters": parametreler,
            },
        }

    def dogrula(self, argumanlar: dict) -> dict:
        """Argümanları doğrular, küçük tip kaymalarını düzeltir ("5" -> 5), temiz kopya döndürür."""
        if not isinstance(argumanlar, dict) or "__ham__" in argumanlar:
            raise ArgumanHatasi("Argümanlar JSON nesnesi olmalı, örn. {\"yol\": \"D:\\\\Belgeler\"}.")
        ozellikler: dict = self.parametreler.get("properties", {})
        zorunlu: list = self.parametreler.get("required", [])
        hatalar = []
        temiz: dict[str, Any] = {}
        for k in argumanlar:
            if k not in ozellikler:
                hatalar.append(f"bilinmeyen parametre '{k}'")
        for k in zorunlu:
            if k not in argumanlar or argumanlar[k] is None:
                hatalar.append(f"zorunlu parametre eksik: '{k}'")
        for k, sema in ozellikler.items():
            if k not in argumanlar or argumanlar[k] is None:
                continue
            deger = _tip_duzelt(argumanlar[k], sema.get("type"))
            tip = sema.get("type")
            if tip in _TIPLER:
                beklenen = _TIPLER[tip]
                # bool, int'in alt sınıfı; integer/number beklerken True kabul etme.
                if not isinstance(deger, beklenen) or (
                    tip in ("integer", "number") and isinstance(deger, bool)
                ):
                    hatalar.append(f"'{k}' {tip} olmalı, gelen: {type(deger).__name__}")
                    continue
            if "enum" in sema and deger not in sema["enum"]:
                hatalar.append(f"'{k}' şunlardan biri olmalı: {sema['enum']}")
                continue
            temiz[k] = deger
        if hatalar:
            raise ArgumanHatasi("; ".join(hatalar))
        return temiz


def _tip_duzelt(deger: Any, tip: str | None) -> Any:
    """Küçük modeller sayıları metin olarak gönderebilir; güvenli dönüşümleri yap."""
    if isinstance(deger, str):
        s = deger.strip()
        if tip == "integer":
            try:
                return int(s)
            except ValueError:
                return deger
        if tip == "number":
            try:
                return float(s.replace(",", "."))
            except ValueError:
                return deger
        if tip == "boolean" and s.lower() in ("true", "false", "evet", "hayır", "hayir"):
            return s.lower() in ("true", "evet")
    return deger


class AracKaydi:
    def __init__(self, araclar: list[Arac] | None = None):
        self._araclar: dict[str, Arac] = {}
        for a in araclar or []:
            self.ekle(a)

    def ekle(self, arac: Arac) -> None:
        if arac.ad in self._araclar:
            raise ValueError(f"Araç zaten kayıtlı: {arac.ad}")
        self._araclar[arac.ad] = arac

    def al(self, ad: str) -> Arac | None:
        return self._araclar.get(ad)

    def adlar(self) -> list[str]:
        return sorted(self._araclar)

    def ollama_tanimlari(self) -> list[dict]:
        return [a.ollama_tanimi() for a in self._araclar.values()]

    def __contains__(self, ad: str) -> bool:
        return ad in self._araclar

    def __len__(self) -> int:
        return len(self._araclar)
