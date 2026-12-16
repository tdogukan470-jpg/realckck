"""belge_ozetle (parça parça özet) + model çağrısı ölçümü. Sahte LLM ile; gerçek modelle PC'de test EDİLMEDİ."""

from __future__ import annotations

import json
import re

import httpx
import pytest

from asistan.ajan import Ajan
from asistan.araclar import AracKaydi, tum_araclar
from asistan.araclar import belge as belge_mod
from asistan.araclar.belge import PARCA_KARAKTER, belge_ozetle, parcala
from asistan.guvenlik import IzinHatasi
from asistan.islem_log import islemleri_oku
from asistan.llm import AracCagrisi, MockLLM, OllamaLLM
from asistan.llm.olcum import olculu_cagir
from pdf_yardimci import pdf_yaz


def _uzun_pdf(yol, sayfa_sayisi):
    sayfalar = []
    for i in range(1, sayfa_sayisi + 1):
        sayfalar.append([f"ISARET-{i:02d}"] + [
            f"Sayfa {i} satir {j}: rapor metni devam ediyor, olcum sonuclari ve aciklamalar." for j in range(14)
        ])
    return pdf_yaz(yol, sayfalar)


class OzetModeli:
    """Özet çağrılarını taklit eder: gördüğü ISARET-xx etiketlerini özetine yazar (bilgi yukarı taşınsın).
    Araçlı çağrı gelirse hata verir (belge_ozetle araç tanımı göndermemeli)."""

    def __init__(self, dolgu: int = 0):
        self.dolgu = dolgu
        self.sistemler: list[str] = []

    def __call__(self, mesajlar, araclar):
        assert araclar is None, "belge_ozetle modele araç tanımı göndermemeli"
        assert [m["role"] for m in mesajlar] == ["system", "user"]
        self.sistemler.append(mesajlar[0]["content"])
        isaretler = sorted(set(re.findall(r"ISARET-\d\d", mesajlar[1]["content"])))
        return "- Gorulen: " + " ".join(isaretler) + (" x" * self.dolgu)


def _llm(n, **kw):
    model = OzetModeli(**kw)
    return MockLLM([model] * n), model


# ------------------------------------------------------------------ parcala


def test_parcala_icerik_kaybolmaz_ve_boyut_asilmaz():
    metin = "\n".join(f"Satır {i}: " + "kelime " * (i % 30) for i in range(800))
    parcalar = parcala(metin, 500)
    assert len(parcalar) > 5
    assert all(len(p["metin"]) <= 500 for p in parcalar)
    assert re.sub(r"\s", "", "".join(p["metin"] for p in parcalar)) == re.sub(r"\s", "", metin)
    assert all(p["sayfa"] is None for p in parcalar)


def test_parcala_cok_uzun_tek_satiri_boler():
    metin = "çok " * 3000  # tek satır, 12.000 karakter
    parcalar = parcala(metin, 1000)
    assert len(parcalar) >= 12 and all(len(p["metin"]) <= 1000 for p in parcalar)
    assert "".join(p["metin"] for p in parcalar).replace(" ", "") == metin.replace(" ", "")


def test_parcala_sayfa_araliklari():
    metin = "\n\n".join(f"--- Sayfa {i} ---\n" + "\n".join(f"s{i} satır {j} " + "a" * 60 for j in range(10))
                        for i in range(1, 8))
    parcalar = parcala(metin, 1500)
    assert parcalar[0]["sayfa"].startswith("1")
    assert parcalar[-1]["sayfa"].endswith("7")
    for p in parcalar:
        sayfalar = sorted({int(x) for x in re.findall(r"s(\d) satır", p["metin"])})
        bas, _, son = p["sayfa"].partition("-")
        assert sayfalar[0] == int(bas) and sayfalar[-1] == int(son or bas)
    # Parça hiçbir zaman sadece sayfa işaretiyle bitmez/başlamaz (içeriksiz parça yok)
    assert all(re.sub(r"--- Sayfa \d+ ---", "", p["metin"]).strip() for p in parcalar)


def test_parcala_bos_metin():
    assert parcala("") == [] and parcala("\n\n--- Sayfa 1 ---\n\n") == []


# ------------------------------------------------------------------ belge_ozetle


def test_kisa_belge_tek_cagri(ortam):
    f = ortam["belgeler"] / "kısa not.txt"
    f.write_text("Toplantı 12 Mart'ta. Bütçe 45.000 TL. Şükrü Bey katılacak.", encoding="utf-8")
    llm = MockLLM(["Genel: toplantı notu.\n- 12 Mart\n- 45.000 TL"])
    r = belge_ozetle(ortam["ayarlar"], llm, str(f))
    assert r["parca_sayisi"] == 1 and r["model_cagrisi"] == 1 and "45.000 TL" in r["ozet"]
    cagri = llm.cagrilar[0]
    assert cagri["araclar"] is None
    assert "45.000 TL" in cagri["mesajlar"][1]["content"] and "Şükrü" in cagri["mesajlar"][1]["content"]
    assert "devami_var" not in r


def test_30_sayfa_pdf_her_sayfa_ozete_ulasir(ortam):
    pdf = _uzun_pdf(ortam["belgeler"] / "Rapor 2026 (son).pdf", 30)
    llm, model = _llm(100)
    r = belge_ozetle(ortam["ayarlar"], llm, str(pdf))
    assert r["sayfa_sayisi"] == 30 and r["parca_sayisi"] >= 10
    assert "devami_var" not in r
    # Her parça çağrısı sınırlı: modele tek seferde ~3000 karakter metin + kısa sistem mesajı
    for c in llm.cagrilar:
        assert sum(len(m["content"]) for m in c["mesajlar"]) < PARCA_KARAKTER + 1500
    # Son özette 30 sayfanın hepsinin izi var (bilgi kademelerden kaybolmadan geçti)
    assert set(re.findall(r"ISARET-\d\d", r["ozet"])) == {f"ISARET-{i:02d}" for i in range(1, 31)}
    assert r["model_cagrisi"] == len(llm.cagrilar) == r["parca_sayisi"] + 1  # kısa özetlerde kademe yok
    assert r["birlestirme_kademesi"] == 0
    # Parça etiketlerinde sayfa numarası var
    assert any("(sayfa 1" in c["mesajlar"][1]["content"] for c in llm.cagrilar)
    print(f"\n[ölçüm] 30 sayfa PDF: {r['toplam_karakter']} karakter, {r['parca_sayisi']} parça, "
          f"{r['model_cagrisi']} model çağrısı, kademe {r['birlestirme_kademesi']}")


def test_uzun_parca_ozetleri_kademeli_birlestirilir_ve_biter(ortam):
    pdf = _uzun_pdf(ortam["belgeler"] / "uzun.pdf", 30)
    llm, _ = _llm(200, dolgu=900)  # model her parçaya ~1800 karakter yazıyor (geveze model)
    r = belge_ozetle(ortam["ayarlar"], llm, str(pdf))
    assert r["birlestirme_kademesi"] >= 1
    for c in llm.cagrilar:  # birleştirme çağrıları da sınırı aşmıyor
        assert len(c["mesajlar"][1]["content"]) <= belge_mod.BIRLESTIRME_SINIRI + 2 * belge_mod.AZAMI_PARCA_OZETI
    assert set(re.findall(r"ISARET-\d\d", r["ozet"])) == {f"ISARET-{i:02d}" for i in range(1, 31)}


def test_odak_ve_uzunluk_sistem_mesajina_girer(ortam):
    f = ortam["belgeler"] / "a.txt"
    f.write_text("\n".join(f"satır {i} " + "b" * 80 for i in range(100)), encoding="utf-8")
    llm, model = _llm(50)
    belge_ozetle(ortam["ayarlar"], llm, str(f), odak="tarihler ve tutarlar", uzunluk="kisa")
    assert all("tarihler ve tutarlar" in s for s in model.sistemler)
    assert "en fazla 3 kısa madde" in model.sistemler[0]
    assert "en fazla 5 madde" in model.sistemler[-1]


def test_cok_uzun_belge_devami_bildirilir(ortam, monkeypatch):
    monkeypatch.setattr(belge_mod, "AZAMI_BELGE_KARAKTER", 5000)
    f = ortam["belgeler"] / "uzun.txt"
    f.write_text("\n".join(f"satır {i:04d} " + "c" * 90 for i in range(200)), encoding="utf-8")  # ~20.000
    llm, _ = _llm(50)
    r = belge_ozetle(ortam["ayarlar"], llm, str(f))
    assert r["devami_var"] is True and r["sonraki_baslangic"] == 5000 and "uyari" in r
    r2 = belge_ozetle(ortam["ayarlar"], llm, str(f), baslangic=r["sonraki_baslangic"])
    assert r2["ozetlenen_aralik"] == "5000-10000"
    toplam = r["toplam_karakter"]
    son = belge_ozetle(ortam["ayarlar"], llm, str(f), baslangic=toplam - 3000)
    assert "devami_var" not in son and son["ozetlenen_aralik"] == f"{toplam - 3000}-{toplam}"
    with pytest.raises(ValueError, match="sonunu geçiyor"):
        belge_ozetle(ortam["ayarlar"], llm, str(f), baslangic=10**6)


def test_metinsiz_pdf_hata(ortam):
    pdf = pdf_yaz(ortam["belgeler"] / "tarama.pdf", [[]])
    with pytest.raises(ValueError, match="metin"):
        belge_ozetle(ortam["ayarlar"], MockLLM([]), str(pdf))


def test_izinli_klasor_disi_reddedilir(ortam):
    f = ortam["disari"] / "gizli.txt"
    f.write_text("gizli", encoding="utf-8")
    llm = MockLLM([])
    with pytest.raises(IzinHatasi):
        belge_ozetle(ortam["ayarlar"], llm, str(f))
    assert llm.cagrilar == []  # izinsiz dosyanın içeriği modele hiç gitmedi


def test_her_cagri_olcumle_loglanir(ortam):
    pdf = _uzun_pdf(ortam["belgeler"] / "r.pdf", 6)
    llm, _ = _llm(20)
    r = belge_ozetle(ortam["ayarlar"], llm, str(pdf))
    log = [k for k in islemleri_oku(ortam["ayarlar"]) if k["islem"] == "llm_cagrisi"]
    assert len(log) == r["model_cagrisi"]
    assert all(k["kaynak"] == "belge_ozetle" and k["mesaj_karakter"] > 0 and k["arac_tanimi_karakter"] == 0
               for k in log)


# ------------------------------------------------------------------ ajan ile


def test_ajan_uzerinden_sadece_son_ozet_baglama_girer(ortam):
    pdf = _uzun_pdf(ortam["belgeler"] / "rapor.pdf", 30)
    model = OzetModeli()
    gorulen = {}

    def son_cevap(mesajlar, araclar):
        assert araclar is not None  # ajan çağrısı
        gorulen["tool"] = [m["content"] for m in mesajlar if m["role"] == "tool"]
        return "Rapor 30 sayfa; ölçüm sonuçlarını anlatıyor."

    # Araçlı çağrı = ajan (son cevap), araçsız çağrı = belge_ozetle'nin iç özet çağrısı
    llm = MockLLM([AracCagrisi("belge_ozetle", {"yol": str(pdf)})]
                  + [lambda m, a: son_cevap(m, a) if a is not None else model(m, a)] * 60)
    s = Ajan(llm, AracKaydi(tum_araclar()), ortam["ayarlar"]).calistir(f"Şu PDF'i özetle: {pdf}")
    assert s.durum == "tamam" and s.adim == 2
    assert len(gorulen["tool"]) == 1
    govde = json.loads(gorulen["tool"][0])
    assert govde["basarili"] and "[kısaltıldı" not in gorulen["tool"][0]
    assert len(gorulen["tool"][0]) < 6000  # ajanın bağlamına sadece son özet girdi
    assert set(re.findall(r"ISARET-\d\d", govde["sonuc"]["ozet"])) == {f"ISARET-{i:02d}" for i in range(1, 31)}
    kaynaklar = [k["kaynak"] for k in islemleri_oku(ortam["ayarlar"]) if k["islem"] == "llm_cagrisi"]
    assert kaynaklar.count("ajan") == 2 and kaynaklar.count("belge_ozetle") == govde["sonuc"]["model_cagrisi"]


def test_model_llm_parametresi_veremez(ortam):
    f = ortam["belgeler"] / "a.txt"
    f.write_text("x", encoding="utf-8")
    kayit = AracKaydi(tum_araclar())
    arac = kayit.al("belge_ozetle")
    assert arac.llm_gerekir and not arac.degistirir
    assert "llm" not in arac.parametreler["properties"]
    llm = MockLLM([AracCagrisi("belge_ozetle", {"yol": str(f), "llm": "baska"}), "Tamam."])
    s = Ajan(llm, kayit, ortam["ayarlar"]).calistir("özetle")
    assert "bilinmeyen parametre 'llm'" in s.arac_cagrilari[0].hata


# ------------------------------------------------------------------ ölçüm (Ollama sayaçları)


def _ollama(prompt_eval_count, num_ctx=8192):
    def isleyici(req):
        return httpx.Response(200, json={
            "message": {"role": "assistant", "content": "tamam"}, "done": True,
            "prompt_eval_count": prompt_eval_count, "eval_count": 12, "total_duration": 2_500_000_000,
        })
    return OllamaLLM("qwen2.5:7b-instruct", istemci=httpx.Client(transport=httpx.MockTransport(isleyici)),
                     secenekler={"num_ctx": num_ctx})


def test_ollama_token_sayisi_loglanir(ortam):
    y = olculu_cagir(_ollama(1234), ortam["ayarlar"], [{"role": "user", "content": "selam ğüş"}], None, "deneme")
    assert y.olcum == {"prompt_eval_count": 1234, "eval_count": 12, "sure_sn": 2.5, "num_ctx": 8192}
    k = islemleri_oku(ortam["ayarlar"])[-1]
    assert k["islem"] == "llm_cagrisi" and k["prompt_eval_count"] == 1234 and k["mesaj_karakter"] == 9
    assert "baglam_uyarisi" not in k


def test_baglam_dolunca_uyari(ortam):
    olculu_cagir(_ollama(8000), ortam["ayarlar"], [{"role": "user", "content": "x"}], None, "deneme")
    assert "baglam_uyarisi" in islemleri_oku(ortam["ayarlar"])[-1]


def test_mock_llm_olcumsuz_da_loglanir(ortam):
    olculu_cagir(MockLLM(["a"]), ortam["ayarlar"], [{"role": "user", "content": "xy"}],
                 [{"type": "function"}], "deneme")
    k = islemleri_oku(ortam["ayarlar"])[-1]
    assert k["mesaj_karakter"] == 2 and k["arac_tanimi_karakter"] > 0 and "prompt_eval_count" not in k
