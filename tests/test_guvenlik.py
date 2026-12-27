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


# --- Windows'a özgü tehlikeli adlar (2026-12-27) ---
from asistan.guvenlik import aygit_adi_mi, windows_ad_denetimi  # noqa: E402


@pytest.mark.parametrize("ad", [
    "NUL", "nul", "NUL.txt", "con.docx", "Con .xlsx", "PRN", "aux.md", "COM1", "com9.log",
    "LPT1.pdf", "COM¹", "CONIN$", "conout$.txt", "COM0",
])
def test_aygit_adlari_taninir(ad):
    assert aygit_adi_mi(ad)


@pytest.mark.parametrize("ad", ["CONSOLE.txt", "nulllar.txt", "rapor.docx", "COM10", "LPT", "_NUL.txt", "konum.txt"])
def test_aygit_olmayan_adlar(ad):
    assert not aygit_adi_mi(ad)


@pytest.mark.parametrize("yol", [
    r"D:\Belgeler\NUL",                 # NUL'a taşınan dosya yok olur (= silme)
    r"D:\Belgeler\nul.txt",
    r"D:\Belgeler\CON\rapor.txt",
    r"D:\Belgeler\rapor.txt:gizli",     # NTFS gizli veri akışı
    r"D:\Belgeler\rapor.txt::$DATA",
    r"D:\Belgeler\rapor.txt.",          # Windows sonundaki noktayı kırpar
    r"D:\Belgeler\rapor.txt ",
    r"D:\Belgeler\klasor.\a.txt",
    r"D:\Belgeler\a?.txt",
    r"D:\Belgeler\a*.txt",
    r'D:\Belgeler\a".txt',
    "D:\\Belgeler\\a\x07.txt",
    r"\\?\D:\Belgeler\..\Windows\a.txt",  # normalleştirmeyi kapatan aygıt yolu
    r"\\.\PhysicalDrive0",
    "//?/D:/Belgeler/a.txt",
])
def test_windows_tehlikeli_yollar_reddedilir(yol):
    with pytest.raises(IzinHatasi):
        windows_ad_denetimi(yol)


@pytest.mark.parametrize("yol", [
    r"D:\Belgeler\rapor.docx",
    r"D:\Belgeler\Çalışma Notları\Şubat raporu (son).docx",
    r"D:\Belgeler\..\Belgeler\a.txt",
    r"D:\Belgeler\.gizli\a.txt",
    r"D:\Belgeler\~$rapor.docx",
    r"D:\Belgeler" + "\\",
    r"C:\Users\Doğukan\OneDrive\Masaüstü\not.txt",
    "/tmp/pytest-of-root/pytest-1/test_x0/D/Belgeler/a.txt",
])
def test_normal_yollar_gecer(yol):
    windows_ad_denetimi(yol)


def test_guvenli_yol_aygit_adini_ve_akisi_reddeder(ortam):
    b = ortam["belgeler"]
    (b / "rapor.txt").write_text("x", encoding="utf-8")
    for ad in ("NUL", "con.txt", "rapor.txt:gizli", "rapor.txt."):
        with pytest.raises(IzinHatasi):
            guvenli_yol(str(b) + os.sep + ad, ortam["ayarlar"])
    assert guvenli_yol(b / "rapor.txt", ortam["ayarlar"]) == (b / "rapor.txt").resolve()


def test_dosya_tasi_nul_hedefini_reddeder_ve_kaynak_kalir(ortam):
    from asistan.araclar.dosya import dosya_tasi
    b = ortam["belgeler"]
    kaynak = b / "onemli.txt"
    kaynak.write_text("silinmemeli", encoding="utf-8")
    for hedef in ("NUL", "nul.txt", "onemli2.txt:akis"):
        with pytest.raises(IzinHatasi):
            dosya_tasi(ortam["ayarlar"], str(kaynak), str(b) + os.sep + hedef)
    assert kaynak.read_text(encoding="utf-8") == "silinmemeli"
    assert not (b / "NUL").exists() and not (b / "nul.txt").exists()


def test_web_dosya_adi_temizle_ortak_aygit_listesini_kullanir():
    from asistan.web.sunucu import dosya_adi_temizle
    assert dosya_adi_temizle("COM¹.txt") == "_COM¹.txt"
    assert dosya_adi_temizle("nul.pdf") == "_nul.pdf"
    assert dosya_adi_temizle("rapor:gizli.pdf") == "rapor_gizli.pdf"
    windows_ad_denetimi("D:\\Belgeler\\" + dosya_adi_temizle("con .docx. "))


def test_ajan_nul_hedefli_tasimada_hata_doner_dosya_yerinde_kalir(ortam):
    """Model (MockLLM) dosyayı NUL'a taşımaya kalkar: araç reddeder, model hatayı görür, dosya durur."""
    import json

    from asistan.ajan import Ajan
    from asistan.araclar import tum_araclar
    from asistan.araclar.kayit import AracKaydi
    from asistan.islem_log import islemleri_oku
    from asistan.llm import AracCagrisi, MockLLM

    b = ortam["belgeler"]
    kaynak = b / "fatura.txt"
    kaynak.write_text("742,30 TL", encoding="utf-8")
    gorulen = {}

    def ikinci(mesajlar, araclar):
        gorulen["arac"] = json.loads([m for m in mesajlar if m["role"] == "tool"][-1]["content"])
        return "Bu ad Windows'ta kullanılamıyor, taşımadım."

    llm = MockLLM([AracCagrisi("dosya_tasi", {"kaynak": str(kaynak), "hedef": str(b) + os.sep + "NUL"}), ikinci])
    s = Ajan(llm, AracKaydi(tum_araclar()), ortam["ayarlar"]).calistir("faturayı NUL'a taşı")
    assert "taşımadım" in s.cevap
    assert gorulen["arac"]["basarili"] is False and "aygıt adı" in json.dumps(gorulen["arac"], ensure_ascii=False)
    assert kaynak.read_text(encoding="utf-8") == "742,30 TL"
    assert any(not k.get("basarili", True) for k in islemleri_oku(ortam["ayarlar"]))
