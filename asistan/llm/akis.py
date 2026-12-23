"""Akış (stream) yardımcıları: model cevabı parça parça gelirken kullanıcıya ne gösterileceği.

Gösterilmeyenler:
- Cevabın başındaki <think>...</think> (qwen3 gibi düşünen modeller): kapanış gelene kadar tutulur,
  sonra atılır.
- Metin olarak yazılmış araç çağrısı (```json {...}```, {"name": ...}, <tool_call>...): küçük modeller
  bunu yapabiliyor. Cevap bu işaretlerle başlıyorsa HİÇ gösterilmez; asıl karar akış bitince ajan
  tarafından verilir (icerikten_arac_cagrilari). Düz metin olduğu anlaşılırsa son cevapta görünür.

Süzgeç sadece ekrana gidecek parçaları seçer. Modelin tam cevabı ayrıca biriktirilir ve geçmişe o
girer (bu süzgeçten geçmez).

Gerçek Ollama akışıyla PC'de test EDİLMEDİ (testler sahte NDJSON ile).
"""

from __future__ import annotations

import inspect
from typing import Any, Callable

AkisFonksiyonu = Callable[[str], None]

_DUSUNCE_AC = "<think>"
_DUSUNCE_KAPA = "</think>"
_ARAC_BASLANGICLARI = ("```", "{", "[", "<tool_call>")
# Karar vermek için en fazla bu kadar karakter beklenir (işaretlerin en uzunu + pay).
_KARAR_PAYI = len("<tool_call>")


class AkisSuzgeci:
    def __init__(self, cikis: AkisFonksiyonu):
        self.cikis = cikis
        self._tampon = ""
        self._durum = "basta"  # basta | dusunce | metin | gizli
        self.gosterilen = ""

    def _yaz(self, metin: str) -> None:
        if metin:
            self.gosterilen += metin
            self.cikis(metin)

    def ekle(self, parca: str) -> None:
        if not parca:
            return
        if self._durum == "metin":
            self._yaz(parca)
            return
        if self._durum == "gizli":
            return
        self._tampon += parca
        self._karar_ver()

    def _karar_ver(self) -> None:
        while True:
            if self._durum == "dusunce":
                i = self._tampon.find(_DUSUNCE_KAPA)
                if i < 0:
                    return
                self._tampon = self._tampon[i + len(_DUSUNCE_KAPA):]
                self._durum = "basta"
                continue
            if self._durum != "basta":
                return
            bas = self._tampon.lstrip()
            if not bas:
                return
            if bas.startswith(_DUSUNCE_AC):
                self._tampon = bas
                self._durum = "dusunce"
                continue
            if any(bas.startswith(isaret) for isaret in _ARAC_BASLANGICLARI):
                self._durum = "gizli"
                self._tampon = ""
                return
            # İşaretlerden birinin başı olabilir mi (örn. "<thi", "``")? Biraz daha bekle.
            if len(bas) < _KARAR_PAYI and any(
                isaret.startswith(bas) for isaret in (_DUSUNCE_AC, *_ARAC_BASLANGICLARI)
            ):
                return
            self._durum = "metin"
            self._tampon = ""
            self._yaz(bas)
            return

    def bitir(self) -> None:
        """Akış bitti: kararsız kalan kısa düz metin varsa gösterilir."""
        if self._durum == "basta":
            bas = self._tampon.lstrip()
            if bas and not any(bas.startswith(i) for i in (_DUSUNCE_AC, *_ARAC_BASLANGICLARI)):
                self._yaz(bas)
        self._tampon = ""


def akis_destekler(llm: Any) -> bool:
    """llm.sohbet `akis` parametresi alıyor mu? (Testlerdeki eski sahte modeller almaz.)"""
    try:
        return "akis" in inspect.signature(llm.sohbet).parameters
    except (TypeError, ValueError, AttributeError):
        return False
