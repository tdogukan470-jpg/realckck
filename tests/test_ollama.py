"""Ollama istemcisi: gerçek Ollama yerine httpx.MockTransport (Ollama /api/chat belgelenmiş biçimi)."""

import json

import httpx
import pytest

from asistan.llm import OllamaHatasi, OllamaLLM
from asistan.llm.ollama import yaniti_coz


def _istemci(isleyici):
    return httpx.Client(transport=httpx.MockTransport(isleyici))


def test_duz_metin_yanit_ve_istek_govdesi():
    gelen = {}

    def isleyici(req):
        gelen["url"] = str(req.url)
        gelen["govde"] = json.loads(req.content)
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "Merhaba Doğukan"}, "done": True})

    llm = OllamaLLM("qwen2.5:7b-instruct", istemci=_istemci(isleyici))
    araclar = [{"type": "function", "function": {"name": "x", "parameters": {}}}]
    y = llm.sohbet([{"role": "user", "content": "selam ğüş"}], araclar)
    assert y.icerik == "Merhaba Doğukan"
    assert y.arac_cagrilari == []
    assert gelen["url"] == "http://127.0.0.1:11434/api/chat"
    assert gelen["govde"]["stream"] is False
    assert gelen["govde"]["tools"] == araclar
    assert gelen["govde"]["messages"][0]["content"] == "selam ğüş"
    assert gelen["govde"]["options"]["temperature"] == 0.2


def test_aracsiz_istekte_tools_gonderilmez():
    gelen = {}

    def isleyici(req):
        gelen["govde"] = json.loads(req.content)
        return httpx.Response(200, json={"message": {"content": "ok"}})

    OllamaLLM("m", istemci=_istemci(isleyici)).sohbet([], None)
    assert "tools" not in gelen["govde"]


def test_tool_calls_dict_ve_metin_argumanlar():
    veri = {
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": "dosya_ara", "arguments": {"desen": "*.xlsx"}}},
                {"function": {"name": "hesapla", "arguments": '{"ifade": "2+2"}'}},
                {"function": {"name": "bozuk", "arguments": "{yarım"}},
                {"function": {}},
            ],
        }
    }
    y = yaniti_coz(veri)
    assert [c.ad for c in y.arac_cagrilari] == ["dosya_ara", "hesapla", "bozuk"]
    assert y.arac_cagrilari[0].argumanlar == {"desen": "*.xlsx"}
    assert y.arac_cagrilari[1].argumanlar == {"ifade": "2+2"}
    assert "__ham__" in y.arac_cagrilari[2].argumanlar


def test_model_yok_404_turkce_mesaj():
    llm = OllamaLLM("yok:7b", istemci=_istemci(lambda r: httpx.Response(404, json={"error": "model not found"})))
    with pytest.raises(OllamaHatasi, match="ollama pull yok:7b"):
        llm.sohbet([])


def test_500_hata():
    llm = OllamaLLM("m", istemci=_istemci(lambda r: httpx.Response(500, json={"error": "out of memory"})))
    with pytest.raises(OllamaHatasi, match="out of memory"):
        llm.sohbet([])


def test_baglanti_yok():
    def isleyici(req):
        raise httpx.ConnectError("refused", request=req)

    with pytest.raises(OllamaHatasi, match="Ollama açık mı"):
        OllamaLLM("m", istemci=_istemci(isleyici)).sohbet([])


def test_zaman_asimi():
    def isleyici(req):
        raise httpx.ReadTimeout("yavaş", request=req)

    with pytest.raises(OllamaHatasi, match="zamanında"):
        OllamaLLM("m", istemci=_istemci(isleyici)).sohbet([])


def test_json_olmayan_yanit():
    llm = OllamaLLM("m", istemci=_istemci(lambda r: httpx.Response(200, text="<html>")))
    with pytest.raises(OllamaHatasi):
        llm.sohbet([])


@pytest.mark.parametrize("url", ["http://ornek.com:11434", "http://192.168.1.10:11434"])
def test_yerel_olmayan_adres_reddedilir(url):
    with pytest.raises(OllamaHatasi, match="yerel değil"):
        OllamaLLM("m", url=url)


def test_modeller_listesi():
    llm = OllamaLLM(
        "m",
        url="http://localhost:11434/",
        istemci=_istemci(lambda r: httpx.Response(200, json={"models": [{"name": "qwen2.5:7b-instruct"}]})),
    )
    assert llm.modeller() == ["qwen2.5:7b-instruct"]
