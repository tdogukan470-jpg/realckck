"""Onay kutusunda Türkçe araç/parametre etiketleri + oluşturma araçlarının önizlemesi (#17).

Linux'ta pytest ile test edildi; Windows PC'de ve gerçek modelle test EDİLMEDİ."""

import os

import pytest
from fastapi.testclient import TestClient

from asistan.araclar import tum_araclar
from asistan.araclar.etiketler import (
    ARAC_ETIKETLERI,
    argumanlari_etiketle,
    deger_gosterimi,
    parametre_etiketi,
)
from asistan.araclar.notlar import db_yolu, not_ekle, notlari_disa_aktar, notlari_disa_aktar_onizleme
from asistan.araclar.ofis import (
    OfisHatasi,
    docx_olustur,
    docx_olustur_onizleme,
    xlsx_olustur_onizleme,
)
from asistan.guvenlik import IzinHatasi
from asistan.llm import AracCagrisi, MockLLM
from asistan.web import uygulama_olustur


def _agac(kok):
    """Klasördeki her şeyin (yol, boyut, mtime) listesi: önizleme hiçbir şeye dokunmamalı."""
    sonuc = []
    for d, klasorler, dosyalar in os.walk(kok):
        for ad in klasorler + dosyalar:
            p = os.path.join(d, ad)
            st = os.stat(p)
            sonuc.append((p, st.st_size, st.st_mtime_ns))
    return sorted(sonuc)


# ------------------------------------------------------------ etiketler


def test_her_aracin_ve_parametrenin_turkce_etiketi_var():
    for a in tum_araclar():
        assert a.ad in ARAC_ETIKETLERI, f"etiket eksik: {a.ad}"
        assert ARAC_ETIKETLERI[a.ad] != a.ad and "_" not in ARAC_ETIKETLERI[a.ad]
        for p in a.parametreler.get("properties", {}):
            et = parametre_etiketi(a.ad, p)
            # a, b, c gibi matematik adları aynı kalabilir; geri kalanı çevrilmiş olmalı
            assert "_" not in et, f"{a.ad}.{p} ham kaldı"
            if len(p) > 1:
                assert et != p, f"{a.ad}.{p} çevrilmemiş"


def test_degistiren_her_aracin_onizlemesi_var():
    eksik = [a.ad for a in tum_araclar() if a.degistirir and a.onizleme is None]
    # not_* araçları varsayılan olarak onay sormaz (onaysiz_araclar); onaylılarda önizleme şart
    assert set(eksik) <= {"not_ekle", "not_guncelle", "not_arsivle"}, eksik


def test_araca_ozel_etiket_ortaktan_once_gelir():
    assert parametre_etiketi("birim_cevir", "kaynak") == "Hangi birimden"
    assert parametre_etiketi("dosya_tasi", "kaynak") == "Nereden"
    assert parametre_etiketi("bilinmeyen_arac", "garip_ad") == "garip_ad"  # gizlenmez


def test_deger_gosterimi():
    assert deger_gosterimi("uzerine_yaz", True) == "Evet"
    assert deger_gosterimi("uzerine_yaz", False) == "Hayır"
    assert deger_gosterimi("yontem", "tur") == "Dosya türüne göre"
    assert deger_gosterimi("tur", "gunluk") == "Günlük"
    assert deger_gosterimi("id", 7) == "7"
    uzun = deger_gosterimi("icerik", "ç" * 1000)
    assert uzun.startswith("ç" * 600) and "toplam 1000 karakter" in uzun
    assert deger_gosterimi("tablo", [["a", "b"], [1, 2]]) == "2 satır"
    assert deger_gosterimi("sayfalar", [{"ad": "Giderler"}, {}]) == "2 sayfa: Giderler, Sayfa2"
    assert deger_gosterimi("baska", {"x": "ğ"}) == '{"x": "ğ"}'  # Türkçe kaçışsız


def test_argumanlari_etiketle_sirayi_korur():
    r = argumanlari_etiketle("silinecekten_geri_al", {"yol": "D:\\Belgeler\\ödev.txt"})
    assert r == [["Geri alınacak dosya", "D:\\Belgeler\\ödev.txt"]]


# ------------------------------------------------------------ docx önizleme


def test_docx_onizleme_yeni_dosya(ortam):
    a, b = ortam["ayarlar"], ortam["belgeler"]
    once = _agac(ortam["disk"])
    o = docx_olustur_onizleme(a, {"yol": str(b / "Rapor.docx"), "icerik": "# Giriş\nmetin\n## Sonuç\n- madde",
                                  "baslik": "Yıl Sonu", "tablo": [["A", "B"], [1, 2]]})
    assert o["baslik"].startswith("Yeni dosya oluşturulacak") and "Rapor.docx" in o["baslik"]
    assert any("Kaydedilecek yer" in s and "Rapor.docx" in s for s in o["satirlar"])
    assert any("2 satırlık tablo" in s for s in o["satirlar"])
    assert "Bölüm: Giriş" in o["satirlar"] and "Bölüm: Sonuç" in o["satirlar"]
    assert "Belge başlığı: Yıl Sonu" in o["satirlar"]
    assert _agac(ortam["disk"]) == once


def test_docx_onizleme_var_olan_ezilmez_ve_ad_dogru_tahmin_edilir(ortam):
    a, b = ortam["ayarlar"], ortam["belgeler"]
    (b / "Rapor.docx").write_bytes(b"eski")
    once = _agac(ortam["disk"])
    arg = {"yol": str(b / "Rapor.docx"), "icerik": "yeni"}
    o = docx_olustur_onizleme(a, arg)
    assert "ezilmeyecek" in o["baslik"] and "Rapor_1.docx" in o["baslik"]
    assert _agac(ortam["disk"]) == once
    r = docx_olustur(a, **arg)
    assert r["yol"] == str(b / "Rapor_1.docx")  # önizleme ile aynı
    assert (b / "Rapor.docx").read_bytes() == b"eski"


def test_docx_onizleme_uzerine_yaz_yedek_der(ortam):
    a, b = ortam["ayarlar"], ortam["belgeler"]
    (b / "Rapor.docx").write_bytes(b"eski")
    o = docx_olustur_onizleme(a, {"yol": str(b / "Rapor.docx"), "icerik": "yeni", "uzerine_yaz": True})
    assert "yedeklenip" in o["baslik"] and "üzerine yazılacak" in o["baslik"]
    assert not a.yedek_dizini.exists() or not any(a.yedek_dizini.rglob("*Rapor*"))  # yedek henüz alınmadı


def test_docx_onizleme_hatalari_aracla_ayni(ortam):
    a, b = ortam["ayarlar"], ortam["belgeler"]
    with pytest.raises(OfisHatasi):
        docx_olustur_onizleme(a, {"yol": str(b / "x.txt"), "icerik": "a"})
    with pytest.raises(OfisHatasi):
        docx_olustur_onizleme(a, {"yol": str(b / "x.docx"), "icerik": "  "})
    with pytest.raises(IzinHatasi):
        docx_olustur_onizleme(a, {"yol": str(ortam["disari"] / "x.docx"), "icerik": "a"})


# ------------------------------------------------------------ xlsx önizleme


def test_xlsx_onizleme_sayfa_ozeti(ortam):
    a, b = ortam["ayarlar"], ortam["belgeler"]
    once = _agac(ortam["disk"])
    o = xlsx_olustur_onizleme(a, {"yol": str(b / "Giderler.xlsx"), "sayfalar": [
        {"ad": "Aralık", "basliklar": ["Kalem", "Tutar"], "satirlar": [["Kira", 5000], ["Fatura", "=2+3"]],
         "toplam_satiri": True},
        {"ad": "Özet", "satirlar": [["x"]]},
    ]})
    assert o["baslik"].startswith("Yeni dosya oluşturulacak")
    s = "\n".join(o["satirlar"])
    assert "Sayfa “Aralık”: 2 satır, 2 sütun, 1 formül, altta toplam satırı — Kalem, Tutar" in s
    assert "Sayfa “Özet”: 1 satır, başlıksız" in s
    assert _agac(ortam["disk"]) == once


def test_xlsx_onizleme_izinsiz_formul_reddedilir(ortam):
    a, b = ortam["ayarlar"], ortam["belgeler"]
    with pytest.raises(Exception):
        xlsx_olustur_onizleme(a, {"yol": str(b / "x.xlsx"),
                                  "sayfalar": [{"satirlar": [["=WEBSERVICE(\"http://x\")"]]}]})


# ------------------------------------------------------------ notları dışa aktar önizleme


def test_disa_aktar_onizleme_veritabani_yaratmaz(ortam):
    a = ortam["ayarlar"]
    assert not db_yolu(a).exists()
    o = notlari_disa_aktar_onizleme(a, {"baslangic": "2026-12-01", "bitis": "2026-12-31"})
    assert "0 not yazılacak" in "\n".join(o["satirlar"])
    assert "01.12.2026 – 31.12.2026" in "\n".join(o["satirlar"])
    assert not db_yolu(a).exists()
    assert not (a.veri_dizini / "disa_aktarim").exists()


def test_disa_aktar_onizleme_not_sayisi_ve_yedek(ortam):
    a, b = ortam["ayarlar"], ortam["belgeler"]
    not_ekle(a, "Toplantı notu çğü", tarih="2026-12-05")
    not_ekle(a, "Başka ay", tarih="2026-11-05")
    arg = {"baslangic": "2026-12-01", "bitis": "2026-12-31", "hedef_klasor": str(b)}
    o = notlari_disa_aktar_onizleme(a, arg)
    assert o["baslik"].startswith("Yeni dosya") and "1 not yazılacak" in "\n".join(o["satirlar"])
    r = notlari_disa_aktar(a, **arg)
    assert r["dosya"] in o["satirlar"][0]
    o2 = notlari_disa_aktar_onizleme(a, arg)
    assert "yedeklenip" in o2["baslik"]


# ------------------------------------------------------------ web onay kutusu


def _istemci(a, llm):
    app = uygulama_olustur(a, llm)
    c = TestClient(app, base_url="http://127.0.0.1:8765")
    c.headers["X-Asistan-Anahtar"] = app.state.sunucu.anahtar
    return c


def test_web_onay_kutusu_turkce_ve_onizlemeli(ortam):
    a, b = ortam["ayarlar"], ortam["belgeler"]
    (b / "Mektup.docx").write_bytes(b"eski")
    llm = MockLLM([
        AracCagrisi("docx_olustur", {"yol": str(b / "Mektup.docx"), "icerik": "# Merhaba\nŞükran"}),
        "Belge hazır.",
    ])
    c = _istemci(a, llm)
    r = c.post("/api/sohbet", json={"mesaj": "mektup yaz"}).json()
    on = r["onay"]
    assert on["arac"] == "docx_olustur" and on["arac_etiketi"] == "Word belgesi oluşturma"
    assert ["Kaydedilecek dosya", str(b / "Mektup.docx")] in on["argumanlar_gosterim"]
    assert ["İçerik", "# Merhaba\nŞükran"] in on["argumanlar_gosterim"]
    assert "Mektup_1.docx" in on["onizleme"]["baslik"] and "ezilmeyecek" in on["onizleme"]["baslik"]
    assert on["argumanlar"]["yol"] == str(b / "Mektup.docx")  # ham argümanlar da duruyor
    assert not (b / "Mektup_1.docx").exists()
    r2 = c.post("/api/onay", json={"sohbet_id": r["sohbet_id"], "onay_id": on["onay_id"], "onay": True}).json()
    assert r2["cevap"] == "Belge hazır."
    assert (b / "Mektup_1.docx").is_file() and (b / "Mektup.docx").read_bytes() == b"eski"
    assert r2["araclar"][0]["etiket"] == "Word belgesi oluşturma"


def test_web_arac_listesi_etiketli(ortam):
    c = _istemci(ortam["ayarlar"], MockLLM(["x"]))
    araclar = c.get("/api/durum").json()["araclar"]
    assert araclar and all(x["etiket"] and x["etiket"] != x["ad"] for x in araclar)
