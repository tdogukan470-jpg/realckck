"""Word/Excel araçları testleri (Linux'ta; Windows PC'de, gerçek Excel/Word'de ve gerçek modelle test edilmedi)."""

import ast
from datetime import date
from pathlib import Path

import docx
import openpyxl
import pytest

from asistan.ajan import Ajan
from asistan.araclar import AracKaydi, tum_araclar
from asistan.araclar import ofis as O
from asistan.guvenlik import IzinHatasi
from asistan.islem_log import islemleri_oku
from asistan.llm import AracCagrisi, MockLLM


@pytest.fixture
def ay(ortam):
    return ortam["ayarlar"]


@pytest.fixture
def b(ortam) -> Path:
    return ortam["belgeler"]


# ---------------------------------------------------------------- hücre değeri / formül


@pytest.mark.parametrize("girdi,beklenen", [
    ("12", 12), ("3,5", 3.5), ("1.234,56", 1234.56), ("1.250", 1250), ("12.5", 12.5), ("-7", -7),
    ("0532 123 45 67", "0532 123 45 67"), ("06100", "06100"), ("Kira", "Kira"), ("", None),
    ("09.12.2026", date(2026, 12, 9)), ("2026-12-09", date(2026, 12, 9)), ("31.02.2026", "31.02.2026"),
    (5, 5), (2.5, 2.5), (True, True), (None, None), ("1,2,3", "1,2,3"), ("12.345.678", 12345678),
])
def test_hucre_degeri(girdi, beklenen):
    sonuc = O.hucre_degeri(girdi)
    assert sonuc == beklenen and type(sonuc) is type(beklenen)


@pytest.mark.parametrize("formul", ["=SUM(B2:B10)", "=ROUND(AVERAGE(B2:B5),2)", '=IF(B2>100,"yüksek","düşük")',
                                    "=SUMIF(A2:A9,\"Market\",B2:B9)", "=B2*1.2", "=sum(B2:B3)"])
def test_formul_izinli(formul):
    assert O.formul_denetle(formul) == formul


@pytest.mark.parametrize("formul", [
    "=WEBSERVICE(\"http://x.com\")", "=HYPERLINK(\"http://x\",\"a\")", "=cmd|'/c calc'!A0",
    "=[dis.xlsx]Sayfa1!A1", "=Sayfa2!A1", "=INDIRECT(\"A1\")", "=CALL(\"x\")", "SUM(A1)",
])
def test_formul_yasak(formul):
    with pytest.raises(O.OfisHatasi):
        O.formul_denetle(formul)


def test_tirnak_icindeki_metin_fonksiyon_sayilmaz():
    assert O.formul_denetle('=IF(A1>0,"WEBSERVICE(x)","")')


# ---------------------------------------------------------------- Word


def test_docx_olustur_ve_ozetle(ay, b):
    icerik = ("# Giriş\nBu bir **önemli** dilekçedir.\nİkinci satır aynı paragraf.\n\n"
              "## İstekler\n- Şeker\n- Çay\n1. Birinci\n2. İkinci\n\nSon paragraf ğüşıöç İĞÜŞÖÇ.")
    s = O.docx_olustur(ay, str(b / "Dilekçe.docx"), icerik, baslik="Kaymakamlığa",
                       tablo=[["Kalem", "Tutar"], ["Kira", 5000], ["Market", None]])
    p = Path(s["yol"])
    assert p.name == "Dilekçe.docx" and p.is_file() and "not" not in s
    d = docx.Document(str(p))
    metinler = [x.text for x in d.paragraphs]
    assert "Kaymakamlığa" in metinler and "Giriş" in metinler
    assert "Bu bir önemli dilekçedir. İkinci satır aynı paragraf." in metinler
    kalin = [r.text for x in d.paragraphs for r in x.runs if r.bold]
    assert "önemli" in kalin
    assert [x.style.name for x in d.paragraphs if x.text in ("Şeker", "Birinci")] == ["List Bullet", "List Number"]
    assert d.tables[0].cell(1, 1).text == "5000" and d.tables[0].cell(2, 1).text == ""
    assert "Son paragraf ğüşıöç İĞÜŞÖÇ." in metinler

    oz = O.docx_ozetle(ay, str(p))
    assert oz["basliklar"] == ["Kaymakamlığa", "Giriş", "İstekler"]
    assert oz["tablo_sayisi"] == 1 and "Kira | 5000" in oz["metin"] and "uyari" not in oz
    assert any(k["islem"] == "docx_olustur" for k in islemleri_oku(ay))


def test_docx_ezmez_ve_uzerine_yazarken_yedekler(ay, b):
    yol = str(b / "rapor.docx")
    O.docx_olustur(ay, yol, "ilk")
    s2 = O.docx_olustur(ay, yol, "ikinci")
    assert s2["yol"].endswith("rapor_1.docx") and "ezilmedi" in s2["not"]
    assert docx.Document(yol).paragraphs[0].text == "ilk"
    s3 = O.docx_olustur(ay, yol, "üçüncü", uzerine_yaz=True)
    assert s3["yol"] == yol and Path(s3["yedek"]).is_file()
    assert docx.Document(s3["yedek"]).paragraphs[0].text == "ilk"
    assert docx.Document(yol).paragraphs[0].text == "üçüncü"
    assert not list(b.glob("~asistan_*"))  # geçici dosya kalmadı


def test_docx_guvenlik_ve_hatalar(ay, ortam, b):
    with pytest.raises(IzinHatasi):
        O.docx_olustur(ay, str(ortam["disari"] / "x.docx"), "a")
    with pytest.raises(IzinHatasi):
        O.docx_olustur(ay, str(ortam["kok"] / "x.docx"), "a")
    with pytest.raises(O.OfisHatasi, match="docx"):
        O.docx_olustur(ay, str(b / "x.txt"), "a")
    with pytest.raises(O.OfisHatasi, match="boş"):
        O.docx_olustur(ay, str(b / "x.docx"), "   ")
    with pytest.raises(FileNotFoundError):
        O.docx_ozetle(ay, str(b / "yok.docx"))
    with pytest.raises(O.OfisHatasi):
        O.docx_ozetle(ay, str(b / "a.pdf"))


def test_kilitli_dosya_icerik_kaybolmaz(ay, b, monkeypatch):
    """Windows'ta Excel'de açık dosya kilitlidir; burada os.replace'in ilk çağrısı PermissionError ile taklit edilir."""
    yol = b / "acik.xlsx"
    O.xlsx_olustur(ay, str(yol), [{"satirlar": [[1]]}])
    gercek = O.os.replace
    sayac = {"n": 0}

    def kilitli(a, h):
        sayac["n"] += 1
        if sayac["n"] == 1:
            raise PermissionError(13, "kilitli")
        return gercek(a, h)

    monkeypatch.setattr(O.os, "replace", kilitli)
    with pytest.raises(O.OfisHatasi, match="acik_1.xlsx"):
        O.xlsx_olustur(ay, str(yol), [{"satirlar": [[2]]}], uzerine_yaz=True)
    assert openpyxl.load_workbook(yol).active["A1"].value == 1
    assert openpyxl.load_workbook(b / "acik_1.xlsx").active["A1"].value == 2
    assert not list(b.glob("~asistan_*"))


def test_docx_alt_klasor_acar(ay, b):
    s = O.docx_olustur(ay, str(b / "Yeni Klasör" / "not.docx"), "merhaba")
    assert Path(s["yol"]).is_file()


def test_docx_ozetle_uzun_belge(ay, b):
    d = docx.Document()
    for _ in range(400):
        d.add_paragraph("kelime " * 10)
    d.save(b / "uzun.docx")
    oz = O.docx_ozetle(ay, str(b / "uzun.docx"))
    assert len(oz["metin"]) == O.AZAMI_OZET_METNI and "uyari" in oz and oz["kelime_sayisi"] == 4000


# ---------------------------------------------------------------- Excel oluşturma


def test_xlsx_olustur_toplam_ve_formul(ay, b):
    s = O.xlsx_olustur(ay, str(b / "Giderler.xlsx"), [
        {"ad": "Aralık", "basliklar": ["Kalem", "Tutar", "Adet", "Not"],
         "satirlar": [["Kira", "5.000", 1, "sabit"], ["Market", "1.250,75", 3, ""], ["Fatura", 0.1, 2, None],
                      ["Ulaşım", 0.2, "=C2+C3", "x"]],
         "toplam_satiri": True},
        {"ad": "Özet", "satirlar": [["Tarih", "09.12.2026"], ["Oran", "=ROUND(2/3,2)"]]},
    ])
    assert s["hesaplanan_toplamlar"] == {"Aralık": {"Tutar": 6251.05}}  # Adet sütununda formül var → toplanmaz
    assert s["formul_sayisi"] == 3 and "bilgi" in s
    wb = openpyxl.load_workbook(s["yol"])
    ws = wb["Aralık"]
    assert [c.value for c in ws[1]] == ["Kalem", "Tutar", "Adet", "Not"]
    assert ws["B2"].value == 5000 and ws["B3"].value == 1250.75 and ws["C5"].value == "=C2+C3"
    assert ws["A6"].value == "TOPLAM" and ws["B6"].value == "=SUM(B2:B5)" and ws["C6"].value is None
    assert ws["A1"].font.bold and ws.freeze_panes == "A2"
    oz = wb["Özet"]
    assert oz["B1"].value.date() == date(2026, 12, 9) and oz["B1"].number_format == "DD.MM.YYYY"
    assert wb.sheetnames == ["Aralık", "Özet"]


def test_xlsx_toplam_kayan_nokta_kesin(ay, b):
    s = O.xlsx_olustur(ay, str(b / "k.xlsx"), [{"basliklar": ["a", "b"], "satirlar": [["x", 0.1], ["y", 0.2]],
                                                 "toplam_satiri": True}])
    assert s["hesaplanan_toplamlar"]["Sayfa1"]["b"] == 0.3  # 0.30000000000000004 değil


def test_xlsx_tehlikeli_formul_reddedilir_dosya_yazilmaz(ay, b):
    with pytest.raises(O.OfisHatasi, match="WEBSERVICE|yasak"):
        O.xlsx_olustur(ay, str(b / "kotu.xlsx"), [{"satirlar": [["=WEBSERVICE(\"http://x\")"]]}])
    with pytest.raises(O.OfisHatasi):
        O.xlsx_olustur(ay, str(b / "kotu.xlsx"), [{"satirlar": [["=cmd|'/c calc'!A0"]]}])
    assert not (b / "kotu.xlsx").exists()


def test_xlsx_hatalar(ay, b, ortam):
    with pytest.raises(O.OfisHatasi):
        O.xlsx_olustur(ay, str(b / "a.xlsx"), [])
    with pytest.raises(O.OfisHatasi, match="bilinmeyen"):
        O.xlsx_olustur(ay, str(b / "a.xlsx"), [{"ad": "x", "satir": [[1]]}])
    with pytest.raises(O.OfisHatasi, match="Aynı sayfa"):
        O.xlsx_olustur(ay, str(b / "a.xlsx"), [{"ad": "A", "satirlar": [[1]]}, {"ad": "a", "satirlar": [[1]]}])
    with pytest.raises(O.OfisHatasi, match="liste"):
        O.xlsx_olustur(ay, str(b / "a.xlsx"), [{"satirlar": [{"a": 1}]}])
    with pytest.raises(O.OfisHatasi, match="xlsx"):
        O.xlsx_olustur(ay, str(b / "a.xls"), [{"satirlar": [[1]]}])
    with pytest.raises(IzinHatasi):
        O.xlsx_olustur(ay, str(ortam["kok"] / "a.xlsx"), [{"satirlar": [[1]]}])


def test_toplam_satiri_metin_false(ay, b):
    s = O.xlsx_olustur(ay, str(b / "f.xlsx"), [{"satirlar": [["a", 1]], "toplam_satiri": "false"}])
    assert "hesaplanan_toplamlar" not in s


def test_xlsx_sayfa_adi_temizlenir(ay, b):
    s = O.xlsx_olustur(ay, str(b / "ad.xlsx"), [{"ad": "Ocak/Şubat: 2026?" + "x" * 40, "satirlar": [[1]]}])
    assert openpyxl.load_workbook(s["yol"]).sheetnames == ["Ocak-Şubat- 2026-xxxxxxxxxxxxxx"]


def test_xlsx_ezmez_ve_yedekler(ay, b):
    yol = str(b / "t.xlsx")
    O.xlsx_olustur(ay, yol, [{"satirlar": [[1]]}])
    assert O.xlsx_olustur(ay, yol, [{"satirlar": [[2]]}])["yol"].endswith("t_1.xlsx")
    s = O.xlsx_olustur(ay, yol, [{"satirlar": [[3]]}], uzerine_yaz=True)
    assert openpyxl.load_workbook(s["yedek"]).active["A1"].value == 1
    assert openpyxl.load_workbook(yol).active["A1"].value == 3


# ---------------------------------------------------------------- Excel analiz


@pytest.fixture
def harcama(b) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Harcamalar"
    ws.append(["Tarih", "Kategori", "Tutar", "Açıklama"])
    ws.append([date(2026, 12, 1), "Market", 250.5, "BİM"])
    ws.append([date(2026, 12, 2), "Ulaşım", 40, "otobüs"])
    ws.append([date(2026, 12, 3), "Market", "1.000,25", "Migros"])  # metin olarak sayı
    ws.append([date(2026, 12, 5), "Kira", 5000, None])
    ws.append([None, None, None, None])  # boş satır atlanır
    ws.append([date(2026, 12, 9), "market", 0.1, "çay"])
    wb.create_sheet("İkinci").append(["x"])
    p = b / "harcama.xlsx"
    wb.save(p)
    return p


def test_xlsx_analiz_sutunlar(ay, harcama):
    s = O.xlsx_analiz(ay, str(harcama))
    assert s["sayfa"] == "Harcamalar" and s["satir_sayisi"] == 5 and s["sayfalar"] == ["Harcamalar", "İkinci"]
    sut = {c["ad"]: c for c in s["sutunlar"]}
    assert sut["Tutar"]["tur"] == "sayi" and sut["Tutar"]["toplam"] == 6290.85
    assert sut["Tutar"]["en_buyuk"] == 5000 and sut["Tutar"]["en_kucuk"] == 0.1 and sut["Tutar"]["ortalama"] == 1258.17
    assert sut["Tarih"]["tur"] == "tarih" and (sut["Tarih"]["ilk"], sut["Tarih"]["son"]) == ("2026-12-01", "2026-12-09")
    assert sut["Kategori"]["tur"] == "metin" and sut["Kategori"]["en_sik"]["Market"] == 2
    assert sut["Açıklama"]["bos"] == 1


def test_xlsx_analiz_gruplama(ay, harcama):
    s = O.xlsx_analiz(ay, str(harcama), grup_sutun="kategori", deger_sutun="TUTAR")
    assert s["gruplar"][0] == {"grup": "Kira", "toplam": 5000, "adet": 1, "ortalama": 5000}
    assert {g["grup"]: g["toplam"] for g in s["gruplar"]}["Market"] == 1250.75
    assert s["grup_genel_toplam"] == 6290.85
    with pytest.raises(O.OfisHatasi, match="Sütun yok"):
        O.xlsx_analiz(ay, str(harcama), grup_sutun="Yok", deger_sutun="Tutar")
    with pytest.raises(O.OfisHatasi, match="hem"):
        O.xlsx_analiz(ay, str(harcama), grup_sutun="Kategori")


def test_xlsx_analiz_sayfa_ve_baslik(ay, harcama):
    assert O.xlsx_analiz(ay, str(harcama), sayfa="ikinci")["sayfa"] == "İkinci"  # Türkçe İ eşleşmeli
    with pytest.raises(O.OfisHatasi, match="Sayfa yok"):
        O.xlsx_analiz(ay, str(harcama), sayfa="Yok")
    s = O.xlsx_analiz(ay, str(harcama), baslik_satiri=0)
    assert s["sutunlar"][0]["ad"] == "Sütun1" and s["satir_sayisi"] == 6


def test_xlsx_analiz_hesaplanmamis_formul_uyarir(ay, b):
    s = O.xlsx_olustur(ay, str(b / "f.xlsx"), [{"basliklar": ["a", "b"], "satirlar": [["x", 1], ["y", 2]],
                                                 "toplam_satiri": True}])
    a = O.xlsx_analiz(ay, s["yol"])
    assert "formül" in a["bilgi"]
    assert {c["ad"]: c for c in a["sutunlar"]}["b"]["toplam"] == 3  # TOPLAM satırı boş sayıldı, çift sayım yok


# ---------------------------------------------------------------- güvenlik + döngü


def test_modulde_silme_cagrisi_yok():
    kaynak = Path(O.__file__).read_text(encoding="utf-8")
    cagrilan = set()
    for dugum in ast.walk(ast.parse(kaynak)):
        if isinstance(dugum, ast.Call):
            f = dugum.func
            cagrilan.add(f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", ""))
    assert not cagrilan & {"remove", "unlink", "rmtree", "rmdir", "removedirs", "truncate"}


def test_araclar_kayitli_ve_sema_gecerli():
    kayit = AracKaydi(tum_araclar())
    for ad in ("docx_olustur", "docx_ozetle", "xlsx_analiz", "xlsx_olustur"):
        assert ad in kayit
    assert kayit.al("xlsx_olustur").degistirir and not kayit.al("xlsx_analiz").degistirir
    assert len(kayit) == 28  # 8 dosya + 1 belge + 7 not + 4 ofis + 5 hesap + 1 koordinat + 2 hafıza


def test_dongu_excel_olustur_sonra_analiz(ay, b):
    """MockLLM: kullanıcı 'giderlerimi Excel'e dök ve toplamı söyle' der."""
    yol = str(b / "giderler.xlsx")
    llm = MockLLM([
        [AracCagrisi("xlsx_olustur", {"yol": yol, "sayfalar": [
            {"ad": "Giderler", "basliklar": ["Kalem", "Tutar"],
             "satirlar": [["Kira", 5000], ["Market", "1.250,5"]], "toplam_satiri": "true"}]})],
        [AracCagrisi("xlsx_analiz", {"yol": yol, "grup_sutun": "Kalem", "deger_sutun": "Tutar"})],
        "Dosya oluşturuldu. Toplam 6.250,50 TL.",
    ])
    sonuc = Ajan(llm, AracKaydi(tum_araclar()), ay).calistir("Giderlerimi Excel'e dök")
    assert sonuc.cevap.startswith("Dosya oluşturuldu")
    assert [c.basarili for c in sonuc.arac_cagrilari] == [True, True]
    assert sonuc.arac_cagrilari[0].sonuc["hesaplanan_toplamlar"]["Giderler"]["Tutar"] == 6250.5
    # TOPLAM satırı formülü hesaplanmamış olarak boş gelir; Kalem grubunda TOPLAM değeri sayı değil → atlanır.
    assert sonuc.arac_cagrilari[1].sonuc["grup_genel_toplam"] == 6250.5


def test_dongu_izinsiz_yol_modele_hata_doner(ay, ortam):
    llm = MockLLM([
        [AracCagrisi("docx_olustur", {"yol": str(ortam["disari"] / "a.docx"), "icerik": "x"})],
        "Oraya yazamıyorum.",
    ])
    sonuc = Ajan(llm, AracKaydi(tum_araclar()), ay).calistir("Masaüstüne yaz")
    assert not sonuc.arac_cagrilari[0].basarili and not (ortam["disari"] / "a.docx").exists()


def test_xlsx_analiz_toplam_satirini_iki_kez_saymaz(ay, b):
    """Excel'de açılıp kaydedilmiş dosyada TOPLAM satırı da sayı içerir; veri sanılırsa toplam 2 katına çıkar."""
    p = b / "kaydedilmis.xlsx"
    kitap = openpyxl.Workbook()
    ws = kitap.active
    ws.append(["Kalem", "Tutar"])
    ws.append(["Kira", 5000])
    ws.append(["Fatura", 1250.5])
    ws.append(["Genel Toplam:", 6250.5])  # elle yazılmış toplam satırı
    kitap.save(p)
    s = O.xlsx_analiz(ay, str(p))
    tutar = s["sutunlar"][1]
    assert tutar["toplam"] == 6250.5 and tutar["sayi_adedi"] == 2 and s["satir_sayisi"] == 2
    assert "4. satır" in s["toplam_satiri_atlandi"]


def test_xlsx_analiz_sum_formullu_satiri_atlar(ay, b):
    p = b / "formullu.xlsx"
    O.xlsx_olustur(ay, str(p), [{"ad": "S", "basliklar": ["Ad", "Tutar"],
                                 "satirlar": [["a", 1], ["b", 2]], "toplam_satiri": True}])
    s = O.xlsx_analiz(ay, str(p))
    assert s["satir_sayisi"] == 2 and "TOPLAM" not in s["sutunlar"][0]["en_sik"]
    assert s["sutunlar"][1]["toplam"] == 3
