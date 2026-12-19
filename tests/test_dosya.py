"""Dosya araçları testleri (Linux'ta; Windows PC'de test edilmedi)."""

import json
import os
from pathlib import Path

import docx
import openpyxl
import pytest

from asistan.ajan import Ajan
from asistan.araclar import AracKaydi
from asistan.araclar.dosya import (
    AZAMI_METIN,
    SILINECEK_KAYIT,
    dosya_araclari,
    dosya_ara,
    dosya_listele,
    dosya_oku,
    dosya_sil_istegi,
    dosya_tasi,
    klasor_duzen_onerisi,
    klasor_duzenle_uygula,
    sadelestir,
)
from asistan.guvenlik import IzinHatasi
from asistan.islem_log import islemleri_oku
from asistan.llm import AracCagrisi, MockLLM


def _pdf_yaz(yol: Path, metin: str) -> None:
    """Dış kütüphane olmadan tek sayfalık, metinli küçük bir PDF yazar."""
    akis = f"BT /F1 12 Tf 72 720 Td ({metin}) Tj ET".encode("latin-1")
    nesneler = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(akis)).encode() + b" >>\nstream\n" + akis + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    cikti = bytearray(b"%PDF-1.4\n")
    konumlar = []
    for i, n in enumerate(nesneler, 1):
        konumlar.append(len(cikti))
        cikti += f"{i} 0 obj\n".encode() + n + b"\nendobj\n"
    xref = len(cikti)
    cikti += f"xref\n0 {len(nesneler) + 1}\n0000000000 65535 f \n".encode()
    for k in konumlar:
        cikti += f"{k:010d} 00000 n \n".encode()
    cikti += f"trailer\n<< /Size {len(nesneler) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    yol.write_bytes(bytes(cikti))


@pytest.fixture
def dolu(ortam):
    b = ortam["belgeler"]
    (b / "Ödev Notları.txt").write_text("Birinci satır\nİSTANBUL toplantısı salı\n", encoding="utf-8")
    (b / "eski.txt").write_bytes("Çalışma şöyle".encode("cp1254"))
    (b / "fatura_ocak.pdf").write_bytes(b"%PDF-1.4 bos")
    _pdf_yaz(b / "rapor.pdf", "Metraj raporu 2026")
    d = docx.Document()
    d.add_paragraph("Dilekçe metni: Şantiye işleri")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Kalem", "Tutar"
    t.cell(1, 0).text, t.cell(1, 1).text = "Beton", "1500"
    d.save(b / "dilekce.docx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Gider"
    ws.append(["Tarih", "Açıklama", "Tutar"])
    ws.append(["2026-12-01", "Çimento", 250.5])
    wb.save(b / "giderler.xlsx")
    alt = b / "Projeler" / "2026"
    alt.mkdir(parents=True)
    (alt / "plan.md").write_text("# Plan\nköprü projesi", encoding="utf-8")
    (b / ".gizli.txt").write_text("x", encoding="utf-8")
    (ortam["kok"] / "config.yaml").write_text("gizli", encoding="utf-8")
    (ortam["disari"] / "fatura_disari.txt").write_text("x", encoding="utf-8")
    return ortam


def test_sadelestir_turkce():
    assert sadelestir("ÖDEV İşleri ŞIK") == "odev isleri sik"
    assert sadelestir("ığüşöç") == "igusoc"


# ---------------------------------------------------------------- listele


def test_listele_klasorler_once_gizliler_yok(dolu):
    s = dosya_listele(dolu["ayarlar"], str(dolu["belgeler"]))
    adlar = [o["ad"] for o in s["ogeler"]]
    assert adlar[0] == "Projeler"
    assert ".gizli.txt" not in adlar
    assert "Ödev Notları.txt" in adlar
    assert s["toplam"] == len(adlar)


def test_listele_asistan_klasorunu_gostermez(dolu):
    s = dosya_listele(dolu["ayarlar"], str(dolu["disk"]))
    adlar = [o["ad"] for o in s["ogeler"]]
    assert "Belgeler" in adlar and "Asistan" not in adlar


def test_listele_izin_disi_ve_yok(dolu):
    with pytest.raises(IzinHatasi):
        dosya_listele(dolu["ayarlar"], str(dolu["disari"]))
    with pytest.raises(IzinHatasi):
        dosya_listele(dolu["ayarlar"], str(dolu["kok"]))
    with pytest.raises(FileNotFoundError):
        dosya_listele(dolu["ayarlar"], str(dolu["belgeler"] / "yok"))


def test_listele_kisayol_gostermez(dolu):
    hedef = dolu["belgeler"] / "disari_kisayol"
    try:
        os.symlink(dolu["disari"], hedef, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink oluşturulamadı")
    adlar = [o["ad"] for o in dosya_listele(dolu["ayarlar"], str(dolu["belgeler"]))["ogeler"]]
    assert "disari_kisayol" not in adlar
    s = dosya_ara(dolu["ayarlar"], str(dolu["disk"]), ad="fatura")
    assert all("disari" not in r["yol"] for r in s["sonuclar"])


# ---------------------------------------------------------------- ara


def test_ara_ad_turkce_ve_buyuk_kucuk(dolu):
    s = dosya_ara(dolu["ayarlar"], str(dolu["disk"]), ad="odev")
    assert [r["ad"] for r in s["sonuclar"]] == ["Ödev Notları.txt"]


def test_ara_desen_ve_uzanti(dolu):
    s = dosya_ara(dolu["ayarlar"], str(dolu["disk"]), ad="fatura*")
    assert [r["ad"] for r in s["sonuclar"]] == ["fatura_ocak.pdf"]  # dışarıdaki görünmez
    s = dosya_ara(dolu["ayarlar"], str(dolu["disk"]), uzanti="PDF, .md")
    assert sorted(r["ad"] for r in s["sonuclar"]) == ["fatura_ocak.pdf", "plan.md", "rapor.pdf"]


def test_ara_icerik(dolu):
    s = dosya_ara(dolu["ayarlar"], str(dolu["disk"]), icerik="istanbul")
    assert len(s["sonuclar"]) == 1
    assert s["sonuclar"][0]["eslesen_satir"] == "İSTANBUL toplantısı salı"
    s = dosya_ara(dolu["ayarlar"], str(dolu["disk"]), icerik="calisma")  # cp1254 dosya
    assert [r["ad"] for r in s["sonuclar"]] == ["eski.txt"]


def test_ara_asistan_klasorunde_aramaz(dolu):
    s = dosya_ara(dolu["ayarlar"], str(dolu["disk"]), ad="config")
    assert s["sonuclar"] == []


def test_ara_derinlik_ve_sinir(dolu):
    s = dosya_ara(dolu["ayarlar"], str(dolu["belgeler"]), uzanti="md", derinlik=1)
    assert s["sonuclar"] == []
    s = dosya_ara(dolu["ayarlar"], str(dolu["belgeler"]), uzanti="txt,pdf", azami=1)
    assert s["bulunan"] == 1 and "uyari" in s


def test_ara_kriter_zorunlu(dolu):
    with pytest.raises(ValueError):
        dosya_ara(dolu["ayarlar"], str(dolu["belgeler"]))


# ---------------------------------------------------------------- oku


def test_oku_txt_utf8_ve_cp1254(dolu):
    b = dolu["belgeler"]
    assert "İSTANBUL" in dosya_oku(dolu["ayarlar"], str(b / "Ödev Notları.txt"))["metin"]
    assert dosya_oku(dolu["ayarlar"], str(b / "eski.txt"))["metin"] == "Çalışma şöyle"


def test_oku_utf8_bom(dolu):
    p = dolu["belgeler"] / "bom.txt"
    p.write_bytes("﻿Şeker".encode("utf-8"))
    assert dosya_oku(dolu["ayarlar"], str(p))["metin"] == "Şeker"


def test_oku_docx_tablo_dahil(dolu):
    s = dosya_oku(dolu["ayarlar"], str(dolu["belgeler"] / "dilekce.docx"))
    assert "Şantiye işleri" in s["metin"]
    assert "Beton | 1500" in s["metin"]
    assert s["tablo"] == 1


def test_oku_xlsx(dolu):
    s = dosya_oku(dolu["ayarlar"], str(dolu["belgeler"] / "giderler.xlsx"))
    assert s["sayfalar"] == ["Gider"]
    assert "Çimento | 250.5" in s["metin"]


def test_oku_pdf(dolu):
    s = dosya_oku(dolu["ayarlar"], str(dolu["belgeler"] / "rapor.pdf"))
    assert "Metraj raporu 2026" in s["metin"]
    assert s["sayfa_sayisi"] == 1


def test_oku_bozuk_pdf_hata_verir(dolu):
    with pytest.raises(Exception):
        dosya_oku(dolu["ayarlar"], str(dolu["belgeler"] / "fatura_ocak.pdf"))


def test_oku_desteklenmeyen_ve_klasor(dolu):
    b = dolu["belgeler"]
    (b / "resim.jpg").write_bytes(b"\xff\xd8")
    with pytest.raises(ValueError, match="okunamıyor"):
        dosya_oku(dolu["ayarlar"], str(b / "resim.jpg"))
    (b / "eski.doc").write_bytes(b"x")
    with pytest.raises(ValueError, match="docx"):
        dosya_oku(dolu["ayarlar"], str(b / "eski.doc"))
    with pytest.raises(IsADirectoryError):
        dosya_oku(dolu["ayarlar"], str(b))


def test_oku_uzun_metin_parcali(dolu):
    p = dolu["belgeler"] / "uzun.txt"
    p.write_text("a" * (AZAMI_METIN + 1500), encoding="utf-8")
    s1 = dosya_oku(dolu["ayarlar"], str(p))
    assert len(s1["metin"]) == AZAMI_METIN and s1["devami_var"] and s1["sonraki_baslangic"] == AZAMI_METIN
    # Devam bilgisi metinden önce gelir (sonuç kesilse bile kaybolmasın).
    anahtarlar = list(s1)
    assert anahtarlar.index("devami_var") < anahtarlar.index("metin") == len(anahtarlar) - 1
    s2 = dosya_oku(dolu["ayarlar"], str(p), baslangic=AZAMI_METIN)
    assert len(s2["metin"]) == 1500 and "devami_var" not in s2


def test_oku_uzun_pdf_parcali_hepsi_okunur(dolu):
    """Uzun PDF: sonraki_baslangic ile ilerleyince her sayfa en az bir kez görülür, sonda devami yok."""
    from pdf_yardimci import pdf_yaz

    p = pdf_yaz(dolu["belgeler"] / "uzun.pdf",
                [[f"SAYFA-{i:02d}"] + [f"satir {j} " * 8 for j in range(20)] for i in range(1, 26)])
    gorulen, bas, tur = set(), 0, 0
    while True:
        tur += 1
        s = dosya_oku(dolu["ayarlar"], str(p), baslangic=bas)
        gorulen.update(x for x in s["metin"].split() if x.startswith("SAYFA-"))
        if not s.get("devami_var"):
            break
        assert s["sonraki_baslangic"] > bas
        bas = s["sonraki_baslangic"]
        assert tur < 50
    assert gorulen == {f"SAYFA-{i:02d}" for i in range(1, 26)}
    assert s["sayfa_sayisi"] == 25 and isinstance(s["toplam_karakter"], int)


def test_oku_izin_disi(dolu):
    with pytest.raises(IzinHatasi):
        dosya_oku(dolu["ayarlar"], str(dolu["disari"] / "fatura_disari.txt"))
    with pytest.raises(IzinHatasi):
        dosya_oku(dolu["ayarlar"], str(dolu["kok"] / "config.yaml"))


# ---------------------------------------------------------------- taşı


def test_tasi_yeniden_adlandir_ve_log(dolu):
    b = dolu["belgeler"]
    s = dosya_tasi(dolu["ayarlar"], str(b / "eski.txt"), str(b / "yeni ad.txt"))
    assert not (b / "eski.txt").exists() and (b / "yeni ad.txt").read_bytes()
    assert s["hedef"].endswith("yeni ad.txt")
    log = [k for k in islemleri_oku(dolu["ayarlar"]) if k["islem"] == "dosya_tasi"]
    assert log and log[-1]["kaynak"].endswith("eski.txt")


def test_tasi_klasore_ve_ezmeme(dolu):
    b = dolu["belgeler"]
    hedef = b / "Projeler"
    (hedef / "eski.txt").write_text("ESKİ İÇERİK", encoding="utf-8")
    s = dosya_tasi(dolu["ayarlar"], str(b / "eski.txt"), str(hedef))
    assert (hedef / "eski.txt").read_text(encoding="utf-8") == "ESKİ İÇERİK"  # ezilmedi
    assert s["hedef"].endswith("eski_1.txt") and "not" in s


def test_tasi_alt_klasor_olusturur(dolu):
    b = dolu["belgeler"]
    s = dosya_tasi(dolu["ayarlar"], str(b / "rapor.pdf"), str(b / "Arşiv" / "2026" / "rapor.pdf"))
    assert Path(s["hedef"]).is_file()


def test_tasi_guvenlik(dolu):
    b, a = dolu["belgeler"], dolu["ayarlar"]
    with pytest.raises(IzinHatasi):
        dosya_tasi(a, str(b / "eski.txt"), str(dolu["disari"] / "x.txt"))
    with pytest.raises(IzinHatasi):
        dosya_tasi(a, str(b / "eski.txt"), str(dolu["kok"] / "x.txt"))
    with pytest.raises(IzinHatasi):
        dosya_tasi(a, str(dolu["disari"] / "fatura_disari.txt"), str(b / "x.txt"))
    with pytest.raises(ValueError, match="kendi içine"):
        dosya_tasi(a, str(b / "Projeler"), str(b / "Projeler" / "2026"))
    with pytest.raises(IzinHatasi):
        dosya_tasi(a, str(dolu["disk"]), str(b / "x"))
    with pytest.raises(ValueError, match="sil_istegi"):
        dosya_tasi(a, str(b / "eski.txt"), str(dolu["disk"] / "_silinecek" / "eski.txt"))
    with pytest.raises(FileNotFoundError):
        dosya_tasi(a, str(b / "yok.txt"), str(b / "x.txt"))
    assert (b / "eski.txt").exists() and (dolu["disari"] / "fatura_disari.txt").exists()


# ---------------------------------------------------------------- silme isteği


def test_sil_istegi_tasir_silmez(dolu):
    b, a = dolu["belgeler"], dolu["ayarlar"]
    s = dosya_sil_istegi(a, str(b / "Projeler" / "2026" / "plan.md"), neden="eski plan")
    yeni = dolu["disk"] / "_silinecek" / "Belgeler" / "Projeler" / "2026" / "plan.md"
    assert yeni.read_text(encoding="utf-8").startswith("# Plan")
    assert not (b / "Projeler" / "2026" / "plan.md").exists()
    assert s["simdiki_yer"] == str(yeni)
    kayit = [json.loads(x) for x in (dolu["disk"] / "_silinecek" / SILINECEK_KAYIT).read_text(encoding="utf-8").splitlines()]
    assert kayit[0]["asil_yer"].endswith("plan.md") and kayit[0]["neden"] == "eski plan"
    assert any(k["islem"] == "dosya_sil_istegi" for k in islemleri_oku(a))


def test_sil_istegi_ayni_ad_ezmez(dolu):
    b, a = dolu["belgeler"], dolu["ayarlar"]
    dosya_sil_istegi(a, str(b / "eski.txt"))
    (b / "eski.txt").write_text("ikinci", encoding="utf-8")
    s = dosya_sil_istegi(a, str(b / "eski.txt"))
    assert s["simdiki_yer"].endswith("eski_1.txt")
    assert len(list((dolu["disk"] / "_silinecek" / "Belgeler").iterdir())) == 2


def test_sil_istegi_sinirlar(dolu):
    a = dolu["ayarlar"]
    with pytest.raises(IzinHatasi):
        dosya_sil_istegi(a, str(dolu["disk"]))
    with pytest.raises(IzinHatasi):
        dosya_sil_istegi(a, str(dolu["kok"] / "config.yaml"))
    with pytest.raises(IzinHatasi):
        dosya_sil_istegi(a, str(dolu["disari"] / "fatura_disari.txt"))
    s = dosya_sil_istegi(a, str(dolu["belgeler"] / "eski.txt"))
    with pytest.raises(ValueError, match="zaten"):
        dosya_sil_istegi(a, s["simdiki_yer"])


def test_silinecek_aramada_cikmaz(dolu):
    dosya_sil_istegi(dolu["ayarlar"], str(dolu["belgeler"] / "fatura_ocak.pdf"))
    s = dosya_ara(dolu["ayarlar"], str(dolu["disk"]), ad="fatura")
    assert s["sonuclar"] == []


def test_modulde_silme_cagrisi_yok():
    """Kaynak koddaki tüm çağrılar taranır: silme yapan hiçbir fonksiyon çağrılmamalı."""
    import ast

    kaynak = Path(__file__).parents[1].joinpath("asistan", "araclar", "dosya.py").read_text(encoding="utf-8")
    yasak = {"remove", "unlink", "rmtree", "rmdir", "removedirs"}
    cagrilan = set()
    for dugum in ast.walk(ast.parse(kaynak)):
        if isinstance(dugum, ast.Call):
            f = dugum.func
            cagrilan.add(f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", ""))
    assert not (cagrilan & yasak)
    assert "move" in cagrilan  # tarama gerçekten çalışıyor


# ---------------------------------------------------------------- klasör düzeni


def test_duzen_onerisi_hicbir_sey_tasimaz(dolu):
    b = dolu["belgeler"]
    once = sorted(p.name for p in b.iterdir())
    s = klasor_duzen_onerisi(dolu["ayarlar"], str(b))
    assert sorted(p.name for p in b.iterdir()) == once
    assert s["ozet"]["PDF"] == 2 and s["ozet"]["Belgeler"] == 3 and s["ozet"]["Tablolar"] == 1
    assert all(o["dosya"] != "plan.md" for o in s["plan"])  # alt klasörlere dokunmaz


def test_duzen_uygula_tur(dolu):
    b = dolu["belgeler"]
    klasor_duzen_onerisi(dolu["ayarlar"], str(b))
    s = klasor_duzenle_uygula(dolu["ayarlar"], str(b))
    assert s["hatali"] == 0 and s["tasinan"] == 6
    assert (b / "PDF" / "rapor.pdf").is_file()
    assert (b / "Tablolar" / "giderler.xlsx").is_file()
    assert (b / ".gizli.txt").exists()  # gizli dosyaya dokunulmadı
    assert (b / "Projeler" / "2026" / "plan.md").exists()
    assert sum(1 for k in islemleri_oku(dolu["ayarlar"]) if k["islem"] == "klasor_duzenle") == 6


def test_duzen_tarih(dolu):
    p = dolu["belgeler"] / "rapor.pdf"
    os.utime(p, (1700000000, 1700000000))  # 2023-11
    s = klasor_duzen_onerisi(dolu["ayarlar"], str(dolu["belgeler"]), yontem="tarih")
    assert any(o["dosya"] == "rapor.pdf" and o["klasor"] == "2023-11" for o in s["plan"])


# ---------------------------------------------------------------- kayıt + ajan döngüsü


def test_araclar_kayitli_ve_degistirenler_isaretli():
    kayit = AracKaydi(dosya_araclari())
    assert len(kayit) == 8
    degistiren = {a.ad for a in dosya_araclari() if a.degistirir}
    assert degistiren == {"dosya_tasi", "dosya_sil_istegi", "silinecekten_geri_al", "klasor_duzenle_uygula"}
    assert all(a.onizleme is not None for a in dosya_araclari() if a.degistirir)
    for t in kayit.ollama_tanimlari():
        assert t["function"]["parameters"]["type"] == "object"


def test_ajan_ile_ara_ve_sil(dolu):
    """Mock model: önce arar, sonra silme isteği yapar, sonra cevap verir."""
    b = dolu["belgeler"]
    llm = MockLLM([
        AracCagrisi("dosya_ara", {"klasor": str(dolu["disk"]), "ad": "fatura", "uzanti": "pdf"}),
        AracCagrisi("dosya_sil_istegi", {"yol": str(b / "fatura_ocak.pdf"), "neden": "kullanıcı istedi"}),
        "Faturayı _silinecek klasörüne taşıdım.",
    ])
    s = Ajan(llm, AracKaydi(dosya_araclari()), dolu["ayarlar"]).calistir("ocak faturasını sil")
    assert s.durum == "tamam" and [c.basarili for c in s.arac_cagrilari] == [True, True]
    assert s.arac_cagrilari[0].sonuc["bulunan"] == 1
    assert (dolu["disk"] / "_silinecek" / "Belgeler" / "fatura_ocak.pdf").exists()


def test_ajan_izin_hatasini_modele_bildirir(dolu):
    llm = MockLLM([
        AracCagrisi("dosya_oku", {"yol": str(dolu["kok"] / "config.yaml")}),
        "O dosyayı okuyamam.",
    ])
    s = Ajan(llm, AracKaydi(dosya_araclari()), dolu["ayarlar"]).calistir("config'i oku")
    assert not s.arac_cagrilari[0].basarili
    assert s.arac_cagrilari[0].hata.startswith("İzin yok")


def test_tasi_ayni_yere_reddedilir(dolu):
    b = dolu["belgeler"]
    with pytest.raises(ValueError, match="aynı"):
        dosya_tasi(dolu["ayarlar"], str(b / "eski.txt"), str(b / "eski.txt"))
    with pytest.raises(ValueError, match="aynı"):
        dosya_tasi(dolu["ayarlar"], str(b / "eski.txt"), str(b))  # zaten bu klasörde
    assert (b / "eski.txt").exists() and not (b / "eski_1.txt").exists()
