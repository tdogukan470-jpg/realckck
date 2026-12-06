"""Sahte LLM: bulutta Ollama modeli indirilemediği için testlerde kullanılır.

Senaryo, sırayla döndürülecek yanıtlardan oluşur. Her öğe:
  - str                     -> düz metin yanıt
  - AracCagrisi             -> tek araç çağrısı
  - list[AracCagrisi]       -> birden fazla araç çağrısı
  - LLMYaniti               -> olduğu gibi
  - callable(mesajlar, araclar) -> LLMYaniti | str   (girdiye göre yanıt üretmek için)
Gelen her çağrı `cagrilar` listesine kaydedilir, testler modele ne gönderildiğini doğrulayabilir.
"""

from __future__ import annotations

import copy
from typing import Any, Callable

from .base import AracCagrisi, LLMYaniti


class SenaryoBitti(RuntimeError):
    """Sahte LLM'e senaryoda olmayan fazladan çağrı yapıldı."""


def _yanita_cevir(oge: Any) -> LLMYaniti:
    if isinstance(oge, LLMYaniti):
        return oge
    if isinstance(oge, str):
        return LLMYaniti(icerik=oge)
    if isinstance(oge, AracCagrisi):
        return LLMYaniti(arac_cagrilari=[oge])
    if isinstance(oge, list) and all(isinstance(x, AracCagrisi) for x in oge):
        return LLMYaniti(arac_cagrilari=list(oge))
    raise TypeError(f"Senaryo öğesi anlaşılamadı: {oge!r}")


class MockLLM:
    def __init__(self, senaryo: list[Any] | None = None):
        self.senaryo = list(senaryo or [])
        self.cagrilar: list[dict] = []

    def sohbet(self, mesajlar: list[dict], araclar: list[dict] | None = None) -> LLMYaniti:
        self.cagrilar.append(
            {"mesajlar": copy.deepcopy(mesajlar), "araclar": copy.deepcopy(araclar)}
        )
        if not self.senaryo:
            raise SenaryoBitti(f"Senaryo bitti; {len(self.cagrilar)}. çağrı beklenmiyordu.")
        oge = self.senaryo.pop(0)
        if callable(oge) and not isinstance(oge, (AracCagrisi, LLMYaniti)):
            oge = oge(mesajlar, araclar)
        return _yanita_cevir(oge)

    @property
    def kalan(self) -> int:
        return len(self.senaryo)


YanitFonksiyonu = Callable[[list[dict], list[dict] | None], Any]
