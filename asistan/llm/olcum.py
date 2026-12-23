"""Ölçülü model çağrısı: her çağrıda modele giden karakter sayısı ve (Ollama verirse) gerçek token
sayısı işlem loguna yazılır. Amaç: 8192 token bağlamın gerçekte ne kadar dolduğunu PC'de görmek.

Bağlam dolarsa Ollama istemin başını SESSİZCE keser (sistem mesajı kaybolabilir). Bu yüzden
prompt_eval_count, num_ctx'in %90'ına ulaşınca logda `baglam_uyarisi` işaretlenir.

Karakter sayısı tahmindir; token sayısı (prompt_eval_count) Ollama'nın ölçtüğüdür.
Gerçek Ollama ile PC'de test EDİLMEDİ.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Callable

from ..islem_log import islem_kaydet
from .akis import akis_destekler
from .base import LLM, LLMYaniti

if TYPE_CHECKING:
    from ..config import Ayarlar

BAGLAM_UYARI_ORANI = 0.9


def mesaj_karakteri(mesajlar: list[dict]) -> int:
    toplam = 0
    for m in mesajlar:
        toplam += len(m.get("content") or "")
        if m.get("tool_calls"):
            toplam += len(json.dumps(m["tool_calls"], ensure_ascii=False))
    return toplam


def olculu_cagir(
    llm: LLM,
    ayarlar: "Ayarlar",
    mesajlar: list[dict],
    araclar: list[dict] | None,
    kaynak: str,
    akis: Callable[[str], None] | None = None,
) -> LLMYaniti:
    """llm.sohbet'i çağırır ve ölçümü loglar. Çağrı hata verirse hata yükselir (log yazılmaz).
    akis: verilirse ve model destekliyorsa cevap parça parça bu fonksiyona da verilir."""
    if akis is not None and akis_destekler(llm):
        yanit = llm.sohbet(mesajlar, araclar, akis=akis)
    else:
        yanit = llm.sohbet(mesajlar, araclar)
    olcum = dict(getattr(yanit, "olcum", None) or {})
    detay: dict = {
        "kaynak": kaynak,
        "mesaj_sayisi": len(mesajlar),
        "mesaj_karakter": mesaj_karakteri(mesajlar),
        "arac_tanimi_karakter": len(json.dumps(araclar, ensure_ascii=False)) if araclar else 0,
        **olcum,
    }
    if akis is not None:
        detay["akis"] = akis_destekler(llm)
    pe, ctx = olcum.get("prompt_eval_count"), olcum.get("num_ctx")
    if isinstance(pe, int) and isinstance(ctx, int) and ctx > 0 and pe >= BAGLAM_UYARI_ORANI * ctx:
        detay["baglam_uyarisi"] = (f"İstem {pe} token, bağlam {ctx}: dolmak üzere ya da dolu; "
                                   "Ollama istemin başını kesmiş olabilir.")
    islem_kaydet(ayarlar, "llm_cagrisi", **detay)
    return yanit
