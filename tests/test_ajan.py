"""Araç döngüsü testleri (MockLLM ile; gerçek model PC'de test edilmedi)."""

import json

import pytest

from asistan.ajan import Ajan, icerikten_arac_cagrilari
from asistan.araclar import Arac, AracKaydi, ArgumanHatasi
from asistan.guvenlik import guvenli_yol
from asistan.islem_log import islemleri_oku
from asistan.llm import AracCagrisi, LLMYaniti, MockLLM


def _topla(ayarlar, a, b):
    return a + b


def _listele(ayarlar, yol):
    p = guvenli_yol(yol, ayarlar)
    return sorted(x.name for x in p.iterdir())


def _patla(ayarlar):
    raise RuntimeError("beklenmeyen")


def _kayit():
    return AracKaydi(
        [
            Arac(
                "topla",
                "İki sayıyı toplar",
                _topla,
                {
                    "type": "object",
                    "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                    "required": ["a", "b"],
                },
            ),
            Arac(
                "listele",
                "Klasör içeriği",
                _listele,
                {"type": "object", "properties": {"yol": {"type": "string"}}, "required": ["yol"]},
            ),
            Arac("patla", "Hep hata verir", _patla),
        ]
    )


def _arac_icerikleri(mesajlar):
    return [json.loads(m["content"]) for m in mesajlar if m["role"] == "tool"]


def test_aracsiz_dogrudan_cevap(ortam):
    llm = MockLLM(["Merhaba!"])
    s = Ajan(llm, _kayit(), ortam["ayarlar"]).calistir("selam")
    assert s.cevap == "Merhaba!" and s.durum == "tamam" and s.adim == 1
    gonderilen = llm.cagrilar[0]
    assert gonderilen["mesajlar"][0]["role"] == "system"
    assert gonderilen["mesajlar"][-1] == {"role": "user", "content": "selam"}
    assert {t["function"]["name"] for t in gonderilen["araclar"]} == {"topla", "listele", "patla"}


def test_arac_cagir_sonucu_modele_ver(ortam):
    def ikinci(mesajlar, araclar):
        son = json.loads(mesajlar[-1]["content"])
        return f"Sonuç {son['sonuc']}"

    llm = MockLLM([AracCagrisi("topla", {"a": 2, "b": "3,5"}), ikinci])
    s = Ajan(llm, _kayit(), ortam["ayarlar"]).calistir("2 ile 3,5 topla")
    assert s.cevap == "Sonuç 5.5"
    assert s.arac_cagrilari[0].basarili
    tool_mesaj = [m for m in s.mesajlar if m["role"] == "tool"][0]
    assert tool_mesaj["tool_name"] == "topla"
    # assistant tool_calls mesajı geçmişte olmalı (Ollama sırası)
    idx = s.mesajlar.index(tool_mesaj)
    assert s.mesajlar[idx - 1]["tool_calls"][0]["function"]["name"] == "topla"
    log = [k for k in islemleri_oku(ortam["ayarlar"]) if k["islem"] != "llm_cagrisi"]
    assert log[-1]["islem"] == "arac:topla" and log[-1]["basarili"] is True


def test_hatali_arguman_duzeltme_dongusu(ortam):
    llm = MockLLM(
        [
            AracCagrisi("topla", {"a": 1}),  # b eksik
            AracCagrisi("topla", {"a": 1, "b": 2, "c": 3}),  # bilinmeyen parametre
            AracCagrisi("topla", {"a": 1, "b": 2}),
            "3",
        ]
    )
    s = Ajan(llm, _kayit(), ortam["ayarlar"]).calistir("1+2")
    assert s.cevap == "3" and s.durum == "tamam"
    icerik = _arac_icerikleri(s.mesajlar)
    assert "zorunlu parametre eksik: 'b'" in icerik[0]["hata"]
    assert "bilinmeyen parametre 'c'" in icerik[1]["hata"]
    assert icerik[2] == {"basarili": True, "sonuc": 3}


def test_bilinmeyen_arac_mevcutlari_soyler(ortam):
    llm = MockLLM([AracCagrisi("dosya_sil", {"yol": "D:\\x"}), "Silme aracım yok."])
    s = Ajan(llm, _kayit(), ortam["ayarlar"]).calistir("sil")
    h = _arac_icerikleri(s.mesajlar)[0]["hata"]
    assert "Böyle bir araç yok: 'dosya_sil'" in h and "listele" in h
    assert s.cevap == "Silme aracım yok."


def test_izin_hatasi_modele_doner_ve_loglanir(ortam):
    a = ortam["ayarlar"]
    llm = MockLLM([AracCagrisi("listele", {"yol": str(ortam["disari"])}), "Oraya erişemiyorum."])
    s = Ajan(llm, _kayit(), a).calistir("dışarıyı listele")
    assert _arac_icerikleri(s.mesajlar)[0]["hata"].startswith("İzin yok")
    log = [k for k in islemleri_oku(a) if k["islem"] != "llm_cagrisi"][-1]
    assert log["basarili"] is False and "İzin yok" in log["hata"]


def test_kok_dizin_araclara_kapali(ortam):
    llm = MockLLM([AracCagrisi("listele", {"yol": str(ortam["kok"])}), "olmaz"])
    s = Ajan(llm, _kayit(), ortam["ayarlar"]).calistir("asistan klasörünü listele")
    assert not s.arac_cagrilari[0].basarili


def test_izinli_klasor_calisir_turkce_ad(ortam):
    (ortam["belgeler"] / "çizim_ğüş.dwg").write_text("x", encoding="utf-8")
    llm = MockLLM([AracCagrisi("listele", {"yol": str(ortam["belgeler"])}), "tamam"])
    s = Ajan(llm, _kayit(), ortam["ayarlar"]).calistir("listele")
    assert s.arac_cagrilari[0].sonuc == ["çizim_ğüş.dwg"]


def test_arac_istisnasi_dongu_cokmez(ortam):
    llm = MockLLM([AracCagrisi("patla"), "Araç hata verdi."])
    s = Ajan(llm, _kayit(), ortam["ayarlar"]).calistir("x")
    assert "RuntimeError: beklenmeyen" in s.arac_cagrilari[0].hata
    assert s.durum == "tamam"


def test_ardisik_hata_siniri(ortam):
    llm = MockLLM([AracCagrisi("patla")] * 5)
    s = Ajan(llm, _kayit(), ortam["ayarlar"], max_hata=3).calistir("x")
    assert s.durum == "hata_siniri" and s.adim == 3
    assert llm.kalan == 2
    assert "yapamadım" in s.cevap


def test_basarili_tur_hata_sayacini_sifirlar(ortam):
    llm = MockLLM(
        [AracCagrisi("patla"), AracCagrisi("patla"), AracCagrisi("topla", {"a": 1, "b": 1}),
         AracCagrisi("patla"), AracCagrisi("patla"), "bitti"]
    )
    s = Ajan(llm, _kayit(), ortam["ayarlar"], max_hata=3).calistir("x")
    assert s.durum == "tamam" and s.cevap == "bitti"


def test_adim_siniri_ozet_ister(ortam):
    llm = MockLLM([AracCagrisi("topla", {"a": 1, "b": 1})] * 3 + ["Özet: 3 kez topladım."])
    s = Ajan(llm, _kayit(), ortam["ayarlar"], max_adim=3).calistir("x")
    assert s.durum == "adim_siniri"
    assert s.cevap == "Özet: 3 kez topladım."
    assert llm.cagrilar[-1]["araclar"] is None


def test_coklu_arac_cagrisi_tek_turda(ortam):
    llm = MockLLM([[AracCagrisi("topla", {"a": 1, "b": 2}), AracCagrisi("topla", {"a": 3, "b": 4})], "3 ve 7"])
    s = Ajan(llm, _kayit(), ortam["ayarlar"]).calistir("x")
    assert [c.sonuc for c in s.arac_cagrilari] == [3, 7]


def test_metin_olarak_yazilmis_arac_cagrisi(ortam):
    llm = MockLLM(
        [LLMYaniti(icerik='```json\n{"name": "topla", "arguments": {"a": 4, "b": 5}}\n```'), "9"]
    )
    s = Ajan(llm, _kayit(), ortam["ayarlar"]).calistir("4+5")
    assert s.arac_cagrilari[0].sonuc == 9 and s.cevap == "9"


def test_gecmis_korunur_sistem_tekrarlanmaz(ortam):
    llm = MockLLM(["tamam"])
    gecmis = [{"role": "system", "content": "eski"}, {"role": "user", "content": "önceki"},
              {"role": "assistant", "content": "cevap"}]
    Ajan(llm, _kayit(), ortam["ayarlar"]).calistir("yeni", gecmis)
    m = llm.cagrilar[0]["mesajlar"]
    assert [x["role"] for x in m] == ["system", "user", "assistant", "user"]
    assert m[0]["content"] != "eski"


def test_bos_cevap(ortam):
    s = Ajan(MockLLM([""]), _kayit(), ortam["ayarlar"]).calistir("x")
    assert "boş" in s.cevap


def test_uzun_sonuc_kisaltilir(ortam):
    kayit = AracKaydi([Arac("uzun", "uzun", lambda a: "x" * 20000)])
    s = Ajan(MockLLM([AracCagrisi("uzun"), "ok"]), kayit, ortam["ayarlar"]).calistir("x")
    tool = [m for m in s.mesajlar if m["role"] == "tool"][0]
    assert len(tool["content"]) < 6200 and "kısaltıldı" in tool["content"]


# --- icerikten_arac_cagrilari ---

@pytest.mark.parametrize(
    "metin,beklenen",
    [
        ('{"name": "topla", "arguments": {"a": 1, "b": 2}}', [("topla", {"a": 1, "b": 2})]),
        ('<tool_call>\n{"name": "topla", "arguments": {"a": 1, "b": 2}}\n</tool_call>', [("topla", {"a": 1, "b": 2})]),
        ('{"function": {"name": "listele", "parameters": {"yol": "D:\\\\"}}}', [("listele", {"yol": "D:\\"})]),
        ('[{"name": "topla", "arguments": "{\\"a\\": 1, \\"b\\": 2}"}]', [("topla", {"a": 1, "b": 2})]),
        ('{"name": "olmayan", "arguments": {}}', []),
        ('Şöyle yapabilirim: {"name": "topla", "arguments": {}}', []),
        ('<tool_call>{"name": "topla", "arguments": {}}</tool_call> ve ek metin', []),
        ("Merhaba, nasılsın?", []),
        ('{"a": 1}', []),
        ("", []),
    ],
)
def test_icerikten_arac_cagrisi(metin, beklenen):
    sonuc = icerikten_arac_cagrilari(metin, _kayit())
    assert [(c.ad, c.argumanlar) for c in sonuc] == beklenen


# --- Arac.dogrula ---

def test_dogrula_tip_ve_enum():
    a = Arac(
        "x", "x", lambda ay, **k: k,
        {"type": "object", "properties": {
            "n": {"type": "integer"}, "f": {"type": "boolean"}, "tur": {"type": "string", "enum": ["docx", "xlsx"]}}},
    )
    assert a.dogrula({"n": "7", "f": "evet", "tur": "docx"}) == {"n": 7, "f": True, "tur": "docx"}
    with pytest.raises(ArgumanHatasi, match="integer"):
        a.dogrula({"n": True})
    with pytest.raises(ArgumanHatasi, match="şunlardan biri"):
        a.dogrula({"tur": "pdf"})
    with pytest.raises(ArgumanHatasi, match="JSON nesnesi"):
        a.dogrula({"__ham__": "{bozuk"})


def test_ayni_arac_iki_kez_kaydedilemez():
    k = _kayit()
    with pytest.raises(ValueError):
        k.ekle(Arac("topla", "", _topla))


# --- sonucu_sigdir: modele giden sonuç kısaltılsa da geçerli JSON kalır ---

def test_sigdir_kisa_sonuca_dokunmaz():
    from asistan.ajan import sonucu_sigdir

    g = {"basarili": True, "sonuc": {"a": 1, "metin": "ç" * 100}}
    assert json.loads(sonucu_sigdir(g)) == g


def test_sigdir_uzun_liste_yariya_iner_ve_kalani_soyler():
    from asistan.ajan import AZAMI_SONUC_KARAKTER, sonucu_sigdir

    g = {"basarili": True, "sonuc": {"toplam": 300, "ogeler": [{"ad": f"dosya_{i}.pdf", "boyut": "1 KB"} for i in range(300)]}}
    t = sonucu_sigdir(g)
    assert len(t) <= AZAMI_SONUC_KARAKTER
    j = json.loads(t)
    ogeler = j["sonuc"]["ogeler"]
    assert ogeler[0]["ad"] == "dosya_0.pdf" and "öğe daha var" in ogeler[-1]
    gosterilen = len(ogeler) - 1
    assert str(300 - gosterilen) in ogeler[-1]
    assert j["sonuc"]["toplam"] == 300 and "uyari" in j and list(j)[0] == "uyari"


def test_sigdir_az_sayida_uzun_metinde_hepsi_kalir():
    """3 uzun not: liste kesilmez, her notun metni kısalır (model 3 notun da varlığını görür)."""
    from asistan.ajan import AZAMI_SONUC_KARAKTER, sonucu_sigdir

    g = {"basarili": True, "sonuc": {"notlar": [{"id": i, "metin": "ş" * 9000} for i in range(3)]}}
    j = json.loads(sonucu_sigdir(g))
    assert [n["id"] for n in j["sonuc"]["notlar"]] == [0, 1, 2]
    assert all("kısaltıldı: 9000 karakterin" in n["metin"] for n in j["sonuc"]["notlar"])
    assert len(sonucu_sigdir(g)) <= AZAMI_SONUC_KARAKTER


def test_sigdir_sonuc_duz_metin():
    from asistan.ajan import AZAMI_SONUC_KARAKTER, sonucu_sigdir

    t = sonucu_sigdir({"basarili": True, "sonuc": "x\n" * 10000})
    assert len(t) <= AZAMI_SONUC_KARAKTER and "kısaltıldı" in json.loads(t)["sonuc"]
