import ntpath
import os
from datetime import datetime

import pytest

from asistan.guvenlik import IzinHatasi, guvenli_yol, icinde_mi, yedekle


def test_izinli_klasor_icindeki_dosya(ortam):
    hedef = ortam["belgeler"] / "rapor.docx"
    assert guvenli_yol(hedef, ortam["ayarlar"]) == hedef.resolve()


def test_henuz_olmayan_dosya_da_kontrol_edilir(ortam):
    hedef = ortam["belgeler"] / "yeni klasör" / "çıktı.xlsx"
    assert guvenli_yol(hedef, ortam["ayarlar"]).name == "çıktı.xlsx"


def test_disaridaki_dosya_reddedilir(ortam):
    with pytest.raises(IzinHatasi):
        guvenli_yol(ortam["disari"] / "gizli.txt", ortam["ayarlar"])


def test_nokta_nokta_ile_kacis_reddedilir(ortam):
    kacis = str(ortam["belgeler"]) + os.sep + ".." + os.sep + ".." + os.sep + "Disari" + os.sep + "x.txt"
    with pytest.raises(IzinHatasi):
        guvenli_yol(kacis, ortam["ayarlar"])


def test_asistan_kendi_klasoru_yasak(ortam):
    with pytest.raises(IzinHatasi):
        guvenli_yol(ortam["kok"] / "config.yaml", ortam["ayarlar"])
    with pytest.raises(IzinHatasi):
        guvenli_yol(ortam["kok"], ortam["ayarlar"])


@pytest.mark.parametrize("yol", ["", "   ", "Belgeler/rapor.docx", "rapor.docx"])
def test_bos_ve_goreli_yol_reddedilir(ortam, yol):
    with pytest.raises(IzinHatasi):
        guvenli_yol(yol, ortam["ayarlar"])


def test_kisayol_ile_disari_kacis_reddedilir(ortam):
    link = ortam["belgeler"] / "kisayol"
    try:
        os.symlink(ortam["disari"], link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Bu sistemde symlink oluşturulamıyor")
    with pytest.raises(IzinHatasi):
        guvenli_yol(link / "gizli.txt", ortam["ayarlar"])


def test_benzer_isimli_kardes_klasor_izinli_sayilmaz(tmp_path, ortam):
    # D:\Belgeler izinliyse D:\Belgeler2 izinli OLMAMALI (basit önek karşılaştırma hatası).
    assert not icinde_mi(str(tmp_path / "Belgeler2" / "a.txt"), str(tmp_path / "Belgeler"))


# --- Windows kuralları (ntpath ile, Linux'ta da çalışır) ---

@pytest.mark.parametrize(
    "yol,kok,beklenen",
    [
        (r"D:\Belgeler\rapor.docx", "D:\\", True),
        (r"d:\belgeler\RAPOR.docx", r"D:\Belgeler", True),  # büyük/küçük harf duyarsız
        (r"D:\Belgeler", r"D:\Belgeler", True),
        (r"C:\Windows\system32", "D:\\", False),  # başka sürücü
        (r"D:\Belgeler2\a.txt", r"D:\Belgeler", False),
        (r"D:\Asistan\logs\x.jsonl", r"D:\Asistan", True),
        (r"D:/Belgeler/rapor.docx", r"D:\Belgeler", True),  # düz bölü
        (r"D:\Belgeler\..\Asistan\config.yaml", r"D:\Belgeler", False),
        (r"D:\Şantiye\Ölçüm.xlsx", r"D:\şantiye", True),
    ],
)
def test_icinde_mi_windows(yol, kok, beklenen):
    assert icinde_mi(yol, kok, yolmodul=ntpath) is beklenen


# --- Yedekleme ---

def test_yedek_olmayan_dosya_icin_none(ortam):
    assert yedekle(ortam["belgeler"] / "yok.txt", ortam["ayarlar"]) is None


def test_yedek_alinir_ve_ezilmez(ortam):
    dosya = ortam["belgeler"] / "not ğüşiöç.txt"
    dosya.write_text("ilk sürüm", encoding="utf-8")
    an = datetime(2026, 12, 6, 10, 30, 0)
    y1 = yedekle(dosya, ortam["ayarlar"], simdi=an)
    dosya.write_text("ikinci sürüm", encoding="utf-8")
    y2 = yedekle(dosya, ortam["ayarlar"], simdi=an)
    assert y1 != y2
    assert y1.read_text(encoding="utf-8") == "ilk sürüm"
    assert y2.read_text(encoding="utf-8") == "ikinci sürüm"
    assert y1.parent == ortam["ayarlar"].yedek_dizini / "2026-12-06"
    assert y1.name == "103000_not ğüşiöç.txt"
    assert y2.name == "103000_not ğüşiöç_1.txt"
