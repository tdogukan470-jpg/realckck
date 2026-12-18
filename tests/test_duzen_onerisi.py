"""klasor_duzenle_uygula öneriye bağlı: sadece öneride gösterilen (ve değişmemiş) dosyalar taşınır."""

import json
import os
import time

import pytest

from asistan.araclar.dosya import (
    klasor_duzen_onerisi,
    klasor_duzenle_onizleme,
    klasor_duzenle_uygula,
)
from asistan.guvenlik import IzinHatasi, guvenli_yol
from asistan.islem_log import islemleri_oku


@pytest.fixture
def m(ortam):
    d = ortam["belgeler"] / "Masaüstü"
    d.mkdir()
    for ad in ("rapor.pdf", "bütçe.xlsx", "şarkı.mp3", "notlar.txt"):
        (d / ad).write_bytes(b"x")
    return d


def _oneri_dosyasi(ortam, kimlik):
    return ortam["ayarlar"].veri_dizini / "oneriler" / f"{kimlik}.json"


def test_oneri_kaydedilir_kimlik_doner(ortam, m):
    s = klasor_duzen_onerisi(ortam["ayarlar"], str(m))
    assert len(s["oneri_kimligi"]) == 8
    kayit = json.loads(_oneri_dosyasi(ortam, s["oneri_kimligi"]).read_text(encoding="utf-8"))
    assert len(kayit["plan"]) == 4 and all(o["boyut"] == 1 for o in kayit["plan"])
    # öneri asistanın kendi klasöründe: dosya araçları oraya erişemez (model değiştiremez)
    with pytest.raises(IzinHatasi):
        guvenli_yol(_oneri_dosyasi(ortam, s["oneri_kimligi"]), ortam["ayarlar"])


def test_oneriden_sonra_gelen_dosya_tasinmaz(ortam, m):
    s = klasor_duzen_onerisi(ortam["ayarlar"], str(m))
    (m / "yeni gelen.pdf").write_bytes(b"y")
    r = klasor_duzenle_uygula(ortam["ayarlar"], str(m), oneri_kimligi=s["oneri_kimligi"])
    assert r["tasinan"] == 4 and r["atlanan"] == 0 and r["hatali"] == 0
    assert (m / "yeni gelen.pdf").is_file()  # yerinde kaldı
    assert (m / "PDF" / "rapor.pdf").is_file()
    assert r["dokunulmayan_yeni_dosya"] == 1 and "yeni gelen.pdf" in r["not"]


def test_kimliksiz_en_yeni_oneri_kullanilir(ortam, m):
    klasor_duzen_onerisi(ortam["ayarlar"], str(m))
    time.sleep(0.01)
    (m / "ikinci.txt").write_bytes(b"z")
    s2 = klasor_duzen_onerisi(ortam["ayarlar"], str(m))
    r = klasor_duzenle_uygula(ortam["ayarlar"], str(m))
    assert r["oneri_kimligi"] == s2["oneri_kimligi"] and r["tasinan"] == 5


def test_kimlik_verilirse_o_oneri_uygulanir(ortam, m):
    s1 = klasor_duzen_onerisi(ortam["ayarlar"], str(m))
    (m / "ikinci.txt").write_bytes(b"z")
    klasor_duzen_onerisi(ortam["ayarlar"], str(m))
    r = klasor_duzenle_uygula(ortam["ayarlar"], str(m), oneri_kimligi=s1["oneri_kimligi"].upper())
    assert r["tasinan"] == 4 and (m / "ikinci.txt").is_file()


def test_degisen_ve_kaybolan_dosya_atlanir(ortam, m):
    s = klasor_duzen_onerisi(ortam["ayarlar"], str(m))
    (m / "notlar.txt").write_bytes(b"icerik degisti")
    (m / "şarkı.mp3").rename(m / "baska.mp3")
    r = klasor_duzenle_uygula(ortam["ayarlar"], str(m), oneri_kimligi=s["oneri_kimligi"])
    assert r["tasinan"] == 2 and r["atlanan"] == 2
    nedenler = {a["dosya"]: a["neden"] for a in r["atlananlar"]}
    assert "değişti" in nedenler["notlar.txt"] and "artık yok" in nedenler["şarkı.mp3"]
    assert (m / "notlar.txt").is_file() and (m / "baska.mp3").is_file()


def test_oneri_yoksa_hata_ve_hicbir_sey_tasinmaz(ortam, m):
    with pytest.raises(ValueError, match="Önce klasor_duzen_onerisi"):
        klasor_duzenle_uygula(ortam["ayarlar"], str(m))
    with pytest.raises(ValueError, match="öneri yok"):
        klasor_duzenle_uygula(ortam["ayarlar"], str(m), oneri_kimligi="../../x")
    assert sorted(p.name for p in m.iterdir()) == ["bütçe.xlsx", "notlar.txt", "rapor.pdf", "şarkı.mp3"]


def test_baska_klasorun_onerisi_ve_yanlis_yontem_reddedilir(ortam, m):
    diger = ortam["belgeler"] / "Diger"
    diger.mkdir()
    (diger / "a.pdf").write_bytes(b"x")
    s = klasor_duzen_onerisi(ortam["ayarlar"], str(diger))
    with pytest.raises(ValueError, match="başka bir klasör"):
        klasor_duzenle_uygula(ortam["ayarlar"], str(m), oneri_kimligi=s["oneri_kimligi"])
    s2 = klasor_duzen_onerisi(ortam["ayarlar"], str(m), yontem="tur")
    with pytest.raises(ValueError, match="yöntemiyle"):
        klasor_duzenle_uygula(ortam["ayarlar"], str(m), yontem="tarih", oneri_kimligi=s2["oneri_kimligi"])
    with pytest.raises(ValueError, match="öneri yok"):  # kimliksiz: tarih yöntemli öneri yok
        klasor_duzenle_uygula(ortam["ayarlar"], str(m), yontem="tarih")


def test_iki_kez_uygulanamaz(ortam, m):
    s = klasor_duzen_onerisi(ortam["ayarlar"], str(m))
    klasor_duzenle_uygula(ortam["ayarlar"], str(m), oneri_kimligi=s["oneri_kimligi"])
    with pytest.raises(ValueError, match="zaten uygulandı"):
        klasor_duzenle_uygula(ortam["ayarlar"], str(m), oneri_kimligi=s["oneri_kimligi"])


def test_eski_oneri_gecersiz(ortam, m):
    s = klasor_duzen_onerisi(ortam["ayarlar"], str(m))
    f = _oneri_dosyasi(ortam, s["oneri_kimligi"])
    k = json.loads(f.read_text(encoding="utf-8"))
    k["zaman"] -= 25 * 3600
    f.write_text(json.dumps(k), encoding="utf-8")
    with pytest.raises(ValueError, match="24 saatten eski"):
        klasor_duzenle_uygula(ortam["ayarlar"], str(m), oneri_kimligi=s["oneri_kimligi"])
    assert (m / "rapor.pdf").is_file()


def test_bozulmus_oneri_kaydi_disari_tasiyamaz(ortam, m):
    """Öneri dosyası bir şekilde değiştirilse bile klasör dışına/dışından taşıma yapılmaz."""
    (ortam["disari"] / "gizli.txt").write_bytes(b"x")
    s = klasor_duzen_onerisi(ortam["ayarlar"], str(m))
    f = _oneri_dosyasi(ortam, s["oneri_kimligi"])
    k = json.loads(f.read_text(encoding="utf-8"))
    k["plan"][0]["hedef"] = str(ortam["disari"] / "X" / "rapor.pdf")
    k["plan"][1]["kaynak"] = str(ortam["disari"] / "gizli.txt")
    f.write_text(json.dumps(k, ensure_ascii=False), encoding="utf-8")
    r = klasor_duzenle_uygula(ortam["ayarlar"], str(m), oneri_kimligi=s["oneri_kimligi"])
    assert r["atlanan"] == 2 and r["tasinan"] == 2
    assert not (ortam["disari"] / "X").exists() and (ortam["disari"] / "gizli.txt").is_file()


def test_onizleme_listeler_dokunmaz(ortam, m):
    s = klasor_duzen_onerisi(ortam["ayarlar"], str(m))
    (m / "notlar.txt").write_bytes(b"degisti")
    (m / "yeni.pdf").write_bytes(b"y")
    once = sorted(p.name for p in m.iterdir())
    o = klasor_duzenle_onizleme(ortam["ayarlar"], {"yol": str(m)})
    assert sorted(p.name for p in m.iterdir()) == once
    assert "3 dosya taşınacak" in o["baslik"] and "1 dosya atlanacak" in o["baslik"]
    assert len(o["satirlar"]) == 4 and not any("yeni.pdf" in x for x in o["satirlar"])
    assert any(x.startswith("rapor.pdf") and "PDF" in x for x in o["satirlar"])
    assert not (ortam["ayarlar"].veri_dizini / "oneriler" / f"{s['oneri_kimligi']}.uygulandi").exists()
    assert not any(k["islem"] == "klasor_duzenle" for k in islemleri_oku(ortam["ayarlar"]))


def test_onizleme_200_satirla_sinirli(ortam):
    d = ortam["belgeler"] / "Cok"
    d.mkdir()
    for i in range(230):
        (d / f"f{i:03d}.txt").write_bytes(b"x")
    klasor_duzen_onerisi(ortam["ayarlar"], str(d))
    o = klasor_duzenle_onizleme(ortam["ayarlar"], {"yol": str(d)})
    assert len(o["satirlar"]) == 200 and o["fazlasi"] == 30 and "230 dosya" in o["baslik"]
