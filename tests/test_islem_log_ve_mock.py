import json

import pytest

from asistan.islem_log import islem_kaydet, islemleri_oku
from asistan.llm import AracCagrisi, LLMYaniti, MockLLM, SenaryoBitti


def test_islem_logu_utf8_jsonl(ortam):
    a = ortam["ayarlar"]
    islem_kaydet(a, "dosya_tasi", kaynak=ortam["belgeler"] / "eski ş.txt", hedef="D:\\Yeni\\ğ.txt")
    islem_kaydet(a, "dosya_oku", basarili=False, hata="İzinli değil")
    kayitlar = islemleri_oku(a)
    assert [k["islem"] for k in kayitlar] == ["dosya_tasi", "dosya_oku"]
    assert kayitlar[0]["kaynak"].endswith("eski ş.txt")
    assert kayitlar[1]["basarili"] is False
    ham = a.islem_log_dosyasi.read_bytes().decode("utf-8")
    assert "ş" in ham  # ensure_ascii=False: dosya okunabilir Türkçe
    for satir in ham.splitlines():
        json.loads(satir)


def test_log_yoksa_bos(ortam):
    assert islemleri_oku(ortam["ayarlar"]) == []


def test_mock_senaryo_sirasi_ve_kayit():
    llm = MockLLM(
        [
            AracCagrisi("dosya_ara", {"desen": "*.xlsx"}),
            [AracCagrisi("a"), AracCagrisi("b", {"x": 1})],
            lambda mesajlar, araclar: f"{len(mesajlar)} mesaj aldım",
            LLMYaniti(icerik="bitti"),
        ]
    )
    r1 = llm.sohbet([{"role": "user", "content": "excel bul"}], araclar=[{"ad": "dosya_ara"}])
    assert r1.arac_cagrilari[0].ad == "dosya_ara"
    assert r1.mesaj()["tool_calls"][0]["function"]["arguments"] == {"desen": "*.xlsx"}
    r2 = llm.sohbet([])
    assert [c.ad for c in r2.arac_cagrilari] == ["a", "b"]
    assert llm.sohbet([{}, {}, {}]).icerik == "3 mesaj aldım"
    assert llm.sohbet([]).icerik == "bitti"
    assert llm.cagrilar[0]["araclar"] == [{"ad": "dosya_ara"}]
    assert llm.kalan == 0
    with pytest.raises(SenaryoBitti):
        llm.sohbet([])


def test_mock_mesajlari_kopyalar():
    llm = MockLLM(["tamam"])
    mesajlar = [{"role": "user", "content": "selam"}]
    llm.sohbet(mesajlar)
    mesajlar[0]["content"] = "değişti"
    assert llm.cagrilar[0]["mesajlar"][0]["content"] == "selam"


def test_duz_yanit_mesaji_tool_calls_icermez():
    assert "tool_calls" not in LLMYaniti(icerik="merhaba").mesaj()
