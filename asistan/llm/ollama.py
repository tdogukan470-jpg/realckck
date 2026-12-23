"""Ollama HTTP istemcisi (/api/chat, tool-calling).

PC'de gerçek Ollama ile test EDİLMEDİ (bulutta model indirilemez). Testler httpx.MockTransport
ile Ollama'nın belgelenmiş yanıt biçimini taklit eder.

Güvenlik: istemci yalnızca yerel adrese bağlanır (config.py ollama_url'i zaten doğrular;
burada da ikinci kez kontrol edilir). Kullanıcı verisi internete gitmez.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable
from urllib.parse import urlparse

import httpx

from ..config import YEREL_OLLAMA_HOSTLARI
from .akis import AkisSuzgeci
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

    def _govde(self, mesajlar: list[dict], araclar: list[dict] | None, akis: bool) -> dict:
        govde: dict[str, Any] = {
            "model": self.model,
            "messages": mesajlar,
            "stream": akis,
            "options": self.secenekler,
        }
        if araclar:
            govde["tools"] = araclar
        return govde

    @staticmethod
    def _ag_hatasi(e: Exception) -> OllamaHatasi:
        if isinstance(e, httpx.ConnectError):
            return OllamaHatasi(
                "Ollama'ya bağlanılamadı. Ollama açık mı? (Görev çubuğunda lama simgesi olmalı "
                "ya da komut satırında 'ollama serve')"
            )
        if isinstance(e, httpx.TimeoutException):
            return OllamaHatasi("Ollama zamanında yanıt vermedi (model çok mu büyük?).")
        return OllamaHatasi(f"Ollama isteği başarısız: {e}")

    def _durum_hatasi(self, kod: int, govde_metni: str) -> OllamaHatasi:
        if kod == 404:
            return OllamaHatasi(f"Model bulunamadı: {self.model}. Kurmak için: ollama pull {self.model}")
        try:
            hata = json.loads(govde_metni).get("error", govde_metni)
        except (ValueError, AttributeError):
            hata = govde_metni
        return OllamaHatasi(f"Ollama hata döndürdü ({kod}): {hata}")

    def sohbet(self, mesajlar: list[dict], araclar: list[dict] | None = None,
               akis: Callable[[str], None] | None = None) -> LLMYaniti:
        if akis is not None:
            return self._sohbet_akis(mesajlar, araclar, akis)
        try:
            r = self._istemci.post(f"{self.url}/api/chat", json=self._govde(mesajlar, araclar, False))
        except httpx.HTTPError as e:
            raise self._ag_hatasi(e) from e
        if r.status_code >= 400:
            raise self._durum_hatasi(r.status_code, r.text)
        try:
            veri = r.json()
        except ValueError as e:
            raise OllamaHatasi("Ollama'dan JSON olmayan yanıt geldi.") from e
        yanit = yaniti_coz(veri)
        yanit.olcum["num_ctx"] = self.secenekler.get("num_ctx")
        return yanit

    def _sohbet_akis(self, mesajlar: list[dict], araclar: list[dict] | None,
                     akis: Callable[[str], None]) -> LLMYaniti:
        """stream=true: Ollama her satırda bir JSON parçası gönderir (NDJSON). Metin parçaları
        süzgeçten (<think>, metin olarak yazılmış araç çağrısı) geçip `akis`'a verilir; araç
        çağrıları ve sayaçlar biriktirilir. Dönen yanıt stream=false ile aynı biçimdedir.
        Gerçek Ollama ile PC'de test EDİLMEDİ (alan adları Ollama belgelerinden)."""
        suzgec = AkisSuzgeci(akis)
        icerik: list[str] = []
        tool_calls: list[dict] = []
        son: dict = {}
        try:
            with self._istemci.stream("POST", f"{self.url}/api/chat",
                                      json=self._govde(mesajlar, araclar, True)) as r:
                if r.status_code >= 400:
                    r.read()
                    raise self._durum_hatasi(r.status_code, r.text)
                for satir in r.iter_lines():
                    if not satir.strip():
                        continue
                    try:
                        parca = json.loads(satir)
                    except ValueError as e:
                        raise OllamaHatasi("Ollama'dan JSON olmayan akış satırı geldi.") from e
                    if not isinstance(parca, dict):
                        continue
                    if parca.get("error"):
                        raise OllamaHatasi(f"Ollama hatası: {parca['error']}")
                    mesaj = parca.get("message") or {}
                    metin = mesaj.get("content") or ""
                    if metin:
                        icerik.append(metin)
                        suzgec.ekle(metin)
                    tool_calls.extend(mesaj.get("tool_calls") or [])
                    if parca.get("done"):
                        son = parca
                        break
        except httpx.HTTPError as e:
            raise self._ag_hatasi(e) from e
        suzgec.bitir()
        veri = {**son, "message": {"role": "assistant", "content": "".join(icerik), "tool_calls": tool_calls}}
        veri.pop("error", None)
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
