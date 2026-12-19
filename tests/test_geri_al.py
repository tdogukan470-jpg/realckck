"""silinecekten_geri_al: _silinecek'e taşınan dosyayı asıl yerine geri taşır (ezmeden, onaylı, loglu).

Linux'ta pytest ile test edildi; Windows PC'de ve gerçek modelle test EDİLMEDİ."""

import json

import pytest
from fastapi.testclient import TestClient

from asistan.araclar.dosya import (
    SILINECEK_KAYIT,
    dosya_listele,
    dosya_sil_istegi,
    dosya_sil_istegi_onizleme,
    dosya_tasi_onizleme,
    silinecekten_geri_al,
    silinecekten_geri_al_onizleme,
)
from asistan.config import ayarlari_dogrula
from asistan.guvenlik import IzinHatasi
from asistan.islem_log import islemleri_oku
from asistan.llm import AracCagrisi, MockLLM
from asistan.web import uygulama_olustur


@pytest.fixture
def o(ortam):
    b = ortam["belgeler"]
    (b / "Ödev Notları.txt").write_text("ilk hâl çğüşıö", encoding="utf-8")
    (b / "Proje").mkdir()
    (b / "Proje" / "plan.md").write_text("# Plan", encoding="utf-8")
    (b / "Proje" / "ek.txt").write_text("ek", encoding="utf-8")
    ortam["cop"] = ortam["disk"] / "_silinecek"
    return ortam


def _kayit(o):
    return [json.loads(x) for x in (o["cop"] / SILINECEK_KAYIT).read_text(encoding="utf-8").splitlines()]


def test_simdiki_yerle_geri_alinir(o):
    a, b = o["ayarlar"], o["belgeler"]
    s = dosya_sil_istegi(a, str(b / "Ödev Notları.txt"), neden="eski")
    assert not (b / "Ödev Notları.txt").exists()
    r = silinecekten_geri_al(a, s["simdiki_yer"])
    assert r["yeni_yer"] == str(b / "Ödev Notları.txt") and "not" not in r
    assert (b / "Ödev Notları.txt").read_text(encoding="utf-8") == "ilk hâl çğüşıö"
    assert not (o["cop"] / "Belgeler" / "Ödev Notları.txt").exists()
    son = _kayit(o)[-1]
    assert son["islem"] == "geri_alindi" and son["geri_yer"] == r["yeni_yer"]
    assert any(k["islem"] == "silinecekten_geri_al" and k["basarili"] for k in islemleri_oku(a))
    # iki kez geri alınamaz
    with pytest.raises(FileNotFoundError):
        silinecekten_geri_al(a, s["simdiki_yer"])


def test_asil_yerle_geri_alinir(o):
    a, b = o["ayarlar"], o["belgeler"]
    dosya_sil_istegi(a, str(b / "Proje" / "plan.md"))
    r = silinecekten_geri_al(a, str(b / "Proje" / "plan.md"))
    assert (b / "Proje" / "plan.md").read_text(encoding="utf-8") == "# Plan"
    assert r["geri_alinan"].endswith("plan.md") and "_silinecek" in r["geri_alinan"]


def test_asil_yerde_yeni_dosya_varsa_ezilmez(o):
    a, b = o["ayarlar"], o["belgeler"]
    s = dosya_sil_istegi(a, str(b / "Ödev Notları.txt"))
    (b / "Ödev Notları.txt").write_text("yeni yazılan", encoding="utf-8")
    on = silinecekten_geri_al_onizleme(a, {"yol": s["simdiki_yer"]})
    assert any("ezilmez" in x and "Ödev Notları_1.txt" in x for x in on["satirlar"])
    r = silinecekten_geri_al(a, s["simdiki_yer"])
    assert r["yeni_yer"].endswith("Ödev Notları_1.txt") and "ezilmedi" in r["not"]
    assert (b / "Ödev Notları.txt").read_text(encoding="utf-8") == "yeni yazılan"
    assert (b / "Ödev Notları_1.txt").read_text(encoding="utf-8") == "ilk hâl çğüşıö"


def test_ayni_yerden_iki_silme_en_yenisi_once(o):
    a, b = o["ayarlar"], o["belgeler"]
    yol = b / "Ödev Notları.txt"
    s1 = dosya_sil_istegi(a, str(yol))
    yol.write_text("ikinci", encoding="utf-8")
    s2 = dosya_sil_istegi(a, str(yol))
    assert s2["simdiki_yer"] != s1["simdiki_yer"]
    # zaman damgası saniye çözünürlüğünde: sıra dosya sırasıyla da korunmalı
    silinecekten_geri_al(a, str(yol))
    assert yol.read_text(encoding="utf-8") == "ikinci"
    r = silinecekten_geri_al(a, str(yol))  # sonra eskisi; asıl yer dolu → _1
    assert r["geri_alinan"] == s1["simdiki_yer"] and r["yeni_yer"].endswith("_1.txt")


def test_geri_al_sonra_yeniden_sil_yine_geri_alinabilir(o):
    """Aynı _silinecek yolu ikinci kez kullanılır: kayıt sırayla işlenmeli."""
    a, b = o["ayarlar"], o["belgeler"]
    yol = str(b / "Proje" / "ek.txt")
    s1 = dosya_sil_istegi(a, yol)
    silinecekten_geri_al(a, s1["simdiki_yer"])
    s2 = dosya_sil_istegi(a, yol)
    assert s2["simdiki_yer"] == s1["simdiki_yer"]
    silinecekten_geri_al(a, yol)
    assert (b / "Proje" / "ek.txt").is_file()


def test_klasor_geri_alinir_ve_icinden_tek_dosya(o):
    a, b = o["ayarlar"], o["belgeler"]
    s = dosya_sil_istegi(a, str(b / "Proje"))
    # klasörün içinden tek dosya: kayıt yok, alt yol yapısına göre
    r = silinecekten_geri_al(a, str(o["cop"] / "Belgeler" / "Proje" / "ek.txt"))
    assert r["yeni_yer"] == str(b / "Proje" / "ek.txt") and "Kayıtta yoktu" in r["not"]
    # kalan klasör (plan.md) bütün olarak
    r2 = silinecekten_geri_al(a, s["simdiki_yer"])
    assert r2["yeni_yer"].endswith("Proje_1")  # Proje/ yeniden oluştu (ek.txt için) → ezilmez
    assert (b / "Proje_1" / "plan.md").is_file() and (b / "Proje" / "ek.txt").is_file()


def test_bulunamazsa_bekleyenleri_soyler(o):
    a, b = o["ayarlar"], o["belgeler"]
    dosya_sil_istegi(a, str(b / "Proje" / "plan.md"))
    with pytest.raises(FileNotFoundError) as e:
        silinecekten_geri_al(a, str(b / "olmayan.txt"))
    assert "plan.md" in str(e.value) and "Geri alınabilecekler" in str(e.value)
    with pytest.raises(FileNotFoundError):
        silinecekten_geri_al(a, str(o["cop"] / "olmayan.txt"))
    with pytest.raises(ValueError, match="kendisi"):
        silinecekten_geri_al(a, str(o["cop"]))


def test_izin_disi_reddedilir(o):
    a = o["ayarlar"]
    with pytest.raises(IzinHatasi):
        silinecekten_geri_al(a, str(o["disari"] / "x.txt"))
    with pytest.raises(IzinHatasi):
        silinecekten_geri_al(a, str(o["kok"] / "config.yaml"))


def test_asil_yer_artik_izinli_degilse_dosya_yerinde_kalir(o, tmp_path):
    """Config değişti: eski izinli klasör (D:\\) artık kapalı, sadece _silinecek'in olduğu yer değil."""
    a, b = o["ayarlar"], o["belgeler"]
    s = dosya_sil_istegi(a, str(b / "Proje" / "plan.md"))
    kayit = o["cop"] / SILINECEK_KAYIT
    satirlar = kayit.read_text(encoding="utf-8").splitlines()
    k = json.loads(satirlar[-1])
    k["asil_yer"] = str(o["disari"] / "plan.md")  # elle bozulmuş kayıt: dışarı kaçış denemesi
    kayit.write_text("\n".join(satirlar[:-1] + [json.dumps(k)]) + "\n", encoding="utf-8")
    with pytest.raises(IzinHatasi):
        silinecekten_geri_al(a, s["simdiki_yer"])
    assert (o["cop"] / "Belgeler" / "Proje" / "plan.md").is_file()
    assert not (o["disari"] / "plan.md").exists()


def test_bozuk_kayit_satiri_atlanir(o):
    a, b = o["ayarlar"], o["belgeler"]
    s = dosya_sil_istegi(a, str(b / "Proje" / "plan.md"))
    with open(o["cop"] / SILINECEK_KAYIT, "a", encoding="utf-8") as f:
        f.write("{bozuk json\n[1,2]\n")
    silinecekten_geri_al(a, s["simdiki_yer"])
    assert (b / "Proje" / "plan.md").is_file()


def test_silinecek_listelenince_asil_yerler_gorunur(o):
    a, b = o["ayarlar"], o["belgeler"]
    dosya_sil_istegi(a, str(b / "Proje" / "plan.md"), neden="eski plan")
    dosya_sil_istegi(a, str(b / "Ödev Notları.txt"))
    silinecekten_geri_al(a, str(b / "Ödev Notları.txt"))
    r = dosya_listele(a, str(o["cop"]))
    assert r["geri_alinabilir_toplam"] == 1
    g = r["geri_alinabilir"][0]
    assert g["asil_yer"] == str(b / "Proje" / "plan.md") and g["neden"] == "eski plan"
    assert "geri_alinabilir" not in dosya_listele(a, str(b))


def test_onizlemeler_hicbir_seye_dokunmaz(o):
    a, b = o["ayarlar"], o["belgeler"]
    on = dosya_sil_istegi_onizleme(a, {"yol": str(b / "Proje")})
    assert "SİLİNMEYECEK" in on["baslik"] and on["baslik"].startswith("Klasör")
    assert on["satirlar"][0].endswith(str(o["cop"] / "Belgeler" / "Proje"))
    assert (b / "Proje").is_dir() and not o["cop"].exists()
    t = dosya_tasi_onizleme(a, {"kaynak": str(b / "Ödev Notları.txt"), "hedef": str(b / "Proje")})
    assert t["satirlar"] == [f"{b / 'Ödev Notları.txt'}  →  {b / 'Proje' / 'Ödev Notları.txt'}"]
    (b / "Proje" / "Ödev Notları.txt").write_text("x", encoding="utf-8")
    t = dosya_tasi_onizleme(a, {"kaynak": str(b / "Ödev Notları.txt"), "hedef": str(b / "Proje")})
    assert "Ödev Notları_1.txt" in t["satirlar"][1]
    assert (b / "Ödev Notları.txt").read_text(encoding="utf-8") == "ilk hâl çğüşıö"


def test_web_onay_kutusu_ile_geri_alma(o):
    """Sahte model geri almak ister → onay kutusunda önizleme → onaylanınca dosya geri gelir."""
    a, b = o["ayarlar"], o["belgeler"]
    s = dosya_sil_istegi(a, str(b / "Proje" / "plan.md"))
    llm = MockLLM([
        AracCagrisi("silinecekten_geri_al", {"yol": str(b / "Proje" / "plan.md")}),
        "plan.md asıl yerine geri kondu.",
    ])
    app = uygulama_olustur(a, llm)
    c = TestClient(app, base_url="http://127.0.0.1:8765")
    c.headers["X-Asistan-Anahtar"] = app.state.sunucu.anahtar
    r = c.post("/api/sohbet", json={"mesaj": "dünkü plan.md'yi geri getir"}).json()
    assert r["durum"] == "onay_bekliyor"
    assert r["onay"]["arac"] == "silinecekten_geri_al"
    on = r["onay"]["onizleme"]
    assert "geri taşınacak" in on["baslik"] and s["simdiki_yer"] in on["satirlar"][0]
    assert not (b / "Proje" / "plan.md").exists()  # onaydan önce dokunulmadı
    r2 = c.post("/api/onay", json={"sohbet_id": r["sohbet_id"], "onay_id": r["onay"]["onay_id"], "onay": True}).json()
    assert r2["cevap"] == "plan.md asıl yerine geri kondu."
    assert (b / "Proje" / "plan.md").read_text(encoding="utf-8") == "# Plan"


def test_web_reddedilirse_dosya_silinecekte_kalir(o):
    a, b = o["ayarlar"], o["belgeler"]
    s = dosya_sil_istegi(a, str(b / "Proje" / "plan.md"))
    llm = MockLLM([AracCagrisi("silinecekten_geri_al", {"yol": s["simdiki_yer"]}), "Tamam, geri almadım."])
    app = uygulama_olustur(a, llm)
    c = TestClient(app, base_url="http://127.0.0.1:8765")
    c.headers["X-Asistan-Anahtar"] = app.state.sunucu.anahtar
    r = c.post("/api/sohbet", json={"mesaj": "geri al"}).json()
    c.post("/api/onay", json={"sohbet_id": r["sohbet_id"], "onay_id": r["onay"]["onay_id"], "onay": False})
    assert (o["cop"] / "Belgeler" / "Proje" / "plan.md").is_file()
    assert not (b / "Proje" / "plan.md").exists()


def test_iki_izinli_kok_ayri_silinecek(tmp_path):
    """İki ayrı izinli klasör: her biri kendi _silinecek'ini kullanır, geri alma doğru köke döner."""
    kok, d1, d2 = tmp_path / "Asistan", tmp_path / "E", tmp_path / "F"
    for d in (kok, d1, d2):
        d.mkdir()
    a = ayarlari_dogrula({"kok_dizin": str(kok), "izinli_klasorler": [str(d1), str(d2)]})
    (d2 / "a.txt").write_text("f", encoding="utf-8")
    s = dosya_sil_istegi(a, str(d2 / "a.txt"))
    assert s["simdiki_yer"] == str(d2 / "_silinecek" / "a.txt")
    silinecekten_geri_al(a, str(d2 / "a.txt"))
    assert (d2 / "a.txt").is_file() and not (d1 / "_silinecek").exists()
