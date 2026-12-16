"""LLM arayüzü. Gerçek istemci (Ollama) ve sahte (Mock) LLM aynı arayüzü uygular.

Mesaj biçimi Ollama /api/chat ile aynıdır:
  {"role": "system"|"user"|"assistant"|"tool", "content": "...", "tool_calls": [...]}
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class AracCagrisi:
    ad: str
    argumanlar: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMYaniti:
    icerik: str = ""
    arac_cagrilari: list[AracCagrisi] = field(default_factory=list)
    # Ölçüm (Ollama'dan): prompt_eval_count (modele giden gerçek token), eval_count, sure_sn, num_ctx.
    # Sahte LLM'de boş kalır. Sohbet geçmişine girmez.
    olcum: dict[str, Any] = field(default_factory=dict)

    def mesaj(self) -> dict:
        """Sohbet geçmişine eklenecek assistant mesajı (Ollama biçimi)."""
        m: dict[str, Any] = {"role": "assistant", "content": self.icerik}
        if self.arac_cagrilari:
            m["tool_calls"] = [
                {"function": {"name": c.ad, "arguments": c.argumanlar}} for c in self.arac_cagrilari
            ]
        return m


class LLM(Protocol):
    def sohbet(self, mesajlar: list[dict], araclar: list[dict] | None = None) -> LLMYaniti: ...
