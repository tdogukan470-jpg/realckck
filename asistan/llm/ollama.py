"""Ollama HTTP istemcisi (/api/chat, tool-calling).

PC'de gerçek Ollama ile test EDİLMEDİ (bulutta model indirilemez). Testler httpx.MockTransport
ile Ollama'nın belgelenmiş yanıt biçimini taklit eder.

Güvenlik: istemci yalnızca yerel adrese bağlanır (config.py ollama_url'i zaten doğrular;
burada da ikinci kez kontrol edilir). Kullanıcı verisi internete gitmez.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse

import httpx

from ..config import YEREL_OLLAMA_HOSTLARI
from .base import AracCagrisi, LLMYaniti


class OllamaHatasi(RuntimeError):
    """Ollama'ya ulaşılamadı ya da beklenmeyen yanıt döndü. Mesaj Türkçe ve kullanıcıya gösterilebilir."""


def _argumanlari_coz(ham: Any) -> dict:
    """Ollama arguments'ı genelde dict verir; bazı modeller JSON metni döndürür."""
    if ham is None or ham == "":
        return {}
    if isinstance(ham, dict):
        return ham
    if isinstance(ham, str):
        try:
            d = json.loads(ham)
        except json.JSONDecodeError:
            return {"__ham__": ham}
        return d if isinstance(d, dict) else {"__ham__": ham}
    return {"__ham__": ham}


def yaniti_coz(veri: dict) -> LLMYaniti:
    """Ollama /api/chat (stream=false) yanıtını LLMYaniti'na çevirir."""
    if not isinstance(veri, dict):
        raise OllamaHatasi("Ollama'dan anlaşılmayan yanıt geldi.")
    if veri.get("error"):
        raise OllamaHatasi(f"Ollama hatası: {veri['error']}")
    mesaj = veri.get("message")
    if not isinstance(mesaj, dict):
        raise OllamaHatasi("Ollama yanıtında 'message' yok.")
    cagrilar = []
    for tc in mesaj.get("tool_calls") or []:
        fn = (tc or {}).get("function") or {}
        ad = fn.get("name")
        if not ad:
            continue
        cagrilar.append(AracCagrisi(ad=str(ad), argumanlar=_argumanlari_coz(fn.get("arguments"))))
    return LLMYaniti(icerik=dusunceyi_ayikla(mesaj.get("content") or ""), arac_cagrilari=cagrilar,
                     olcum=olcumu_coz(veri))


def olcumu_coz(veri: dict) -> dict:
    """Ollama yanıtındaki sayaçlar (belgelenmiş alanlar; gerçek Ollama ile PC'de doğrulanmadı).
    prompt_eval_count: modele giden istemin GERÇEK token sayısı (bağlam doluluğu için asıl ölçü).
    Not: Ollama istem önbellekten geldiğinde bu alanı göndermeyebilir."""
    olcum: dict[str, Any] = {}
    for alan in ("prompt_eval_count", "eval_count"):
        if isinstance(veri.get(alan), int):
            olcum[alan] = veri[alan]
    if isinstance(veri.get("total_duration"), (int, float)):
        olcum["sure_sn"] = round(veri["total_duration"] / 1e9, 2)
    return olcum


_DUSUNCE = re.compile(r"^\s*<think>.*?</think>\s*", re.DOTALL)


def dusunceyi_ayikla(icerik: str) -> str:
    """qwen3 gibi "düşünen" modeller cevabın başına <think>...</think> yazabilir; kullanıcıya gösterilmez.
    (Gerçek qwen3 ile PC'de test edilmedi; Ollama sürümüne göre düşünce ayrı alanda da gelebilir.)"""
    return _DUSUNCE.sub("", icerik, count=1)


class OllamaLLM:
    def __init__(
        self,
        model: str,
        url: str = "http://127.0.0.1:11434",
        zaman_asimi: float = 300.0,
        secenekler: dict | None = None,
        istemci: httpx.Client | None = None,
    ):
        if urlparse(url).hostname not in YEREL_OLLAMA_HOSTLARI:
            raise OllamaHatasi(f"Ollama adresi yerel değil: {url}. Veri internete gönderilmez.")
        self.model = model
        self.url = url.rstrip("/")
        # Düşük sıcaklık: araç seçimi daha tutarlı olsun. num_ctx 8192: 6 GB VRAM için makul (tahmin).
        self.secenekler = {"temperature": 0.2, "num_ctx": 8192, **(secenekler or {})}
        # trust_env=False: sistem proxy ayarı yerel isteği başka yere yönlendirmesin.
        self._istemci = istemci or httpx.Client(timeout=zaman_asimi, trust_env=False)

    def sohbet(self, mesajlar: list[dict], araclar: list[dict] | None = None) -> LLMYaniti:
        govde: dict[str, Any] = {
            "model": self.model,
            "messages": mesajlar,
            "stream": False,
            "options": self.secenekler,
        }
        if araclar:
            govde["tools"] = araclar
        try:
            r = self._istemci.post(f"{self.url}/api/chat", json=govde)
        except httpx.ConnectError as e:
            raise OllamaHatasi(
                "Ollama'ya bağlanılamadı. Ollama açık mı? (Görev çubuğunda lama simgesi olmalı "
                "ya da komut satırında 'ollama serve')"
            ) from e
        except httpx.TimeoutException as e:
            raise OllamaHatasi("Ollama zamanında yanıt vermedi (model çok mu büyük?).") from e
        except httpx.HTTPError as e:
            raise OllamaHatasi(f"Ollama isteği başarısız: {e}") from e

        if r.status_code == 404:
            raise OllamaHatasi(
                f"Model bulunamadı: {self.model}. Kurmak için: ollama pull {self.model}"
            )
        if r.status_code >= 400:
            try:
                hata = r.json().get("error", r.text)
            except ValueError:
                hata = r.text
            raise OllamaHatasi(f"Ollama hata döndürdü ({r.status_code}): {hata}")
        try:
            veri = r.json()
        except ValueError as e:
            raise OllamaHatasi("Ollama'dan JSON olmayan yanıt geldi.") from e
        yanit = yaniti_coz(veri)
        yanit.olcum["num_ctx"] = self.secenekler.get("num_ctx")
        return yanit

    def modeller(self) -> list[str]:
        """Yüklü modellerin adları (/api/tags)."""
        try:
            r = self._istemci.get(f"{self.url}/api/tags")
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise OllamaHatasi("Ollama'ya bağlanılamadı.") from e
        return [m.get("name", "") for m in r.json().get("models", [])]

    def gpu_orani(self) -> float | None:
        """Bu modelin ekran kartı belleğine (VRAM) sığan oranı, 0-1 (/api/ps). Model yüklü değilse None.
        1.0'dan küçükse model kısmen işlemcide çalışıyor demektir (yavaşlar)."""
        try:
            r = self._istemci.get(f"{self.url}/api/ps")
            r.raise_for_status()
            modeller = r.json().get("models", [])
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
        for m in modeller:
            if m.get("name") in (self.model, f"{self.model}:latest") or m.get("model") == self.model:
                boyut, vram = m.get("size") or 0, m.get("size_vram") or 0
                return round(vram / boyut, 3) if boyut else None
        return None
