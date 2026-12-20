"""Word ve Excel araçları: docx_olustur, docx_ozetle, xlsx_analiz, xlsx_olustur.

(Excel/Word'ün düz metin okuması için dosya_oku zaten var; bu modül yapı, analiz ve oluşturma ekler.)

Güvenlik (değiştirilemez):
- Her yol guvenli_yol() üzerinden geçer: sadece izinli klasörler, D:\\Asistan kapalı.
- Var olan dosya varsayılan olarak EZİLMEZ: yeni ad verilir (_1, _2).
  `uzerine_yaz=true` verilirse önce yedeklenir (yedekle()), sonra yazılır.
- Dosya önce aynı klasörde geçici bir ada yazılır, sonra yerine konur (yarım dosya kalmasın).
- Excel formülleri izin listesindeki fonksiyonlarla sınırlı (SUM, AVERAGE, IF...). WEBSERVICE, HYPERLINK,
  DDE ('cmd|...') gibi dışarıya erişen ya da komut çalıştırabilen formüller reddedilir.
- Her oluşturma işlem loguna yazılır. Bu modülde silme çağrısı yoktur (AST testiyle denetlenir).

Hesaplar Python'da kesin yapılır (xlsx_analiz, toplam satırı); model sayıları kafadan uydurmasın diye
sonuçlar araçtan döner. openpyxl formülleri HESAPLAMAZ: formüllü dosya Excel'de açılınca hesaplanır;
aynı değerler araç sonucunda ayrıca 'hesaplanan_toplamlar' olarak verilir.

Linux'ta pytest ile test edildi; Windows PC'de, gerçek Excel/Word'de ve gerçek modelle test EDİLMEDİ.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from ..config import Ayarlar
from ..guvenlik import guvenli_yol, yedekle
from ..islem_log import islem_kaydet
from .dosya import sadelestir
from .kayit import Arac

AZAMI_SATIR = 5000  # xlsx_olustur tek sayfada en fazla bu kadar veri satırı
AZAMI_SUTUN = 50
AZAMI_SAYFA = 10
AZAMI_ANALIZ_SATIRI = 100000
AZAMI_OZET_METNI = 15000
AZAMI_DOCX_METNI = 100000

IZINLI_FORMUL_FONKSIYONLARI = {
    "SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA", "COUNTBLANK", "ROUND", "ROUNDUP", "ROUNDDOWN",
    "ABS", "IF", "IFERROR", "AND", "OR", "NOT", "SUMIF", "SUMIFS", "COUNTIF", "COUNTIFS", "AVERAGEIF",
    "AVERAGEIFS", "PRODUCT", "SQRT", "POWER", "MOD", "INT", "MEDIAN", "VLOOKUP", "HLOOKUP", "INDEX", "MATCH",
    "LEFT", "RIGHT", "MID", "LEN", "UPPER", "LOWER", "TRIM", "CONCATENATE", "TEXT", "TODAY", "DATE",
    "YEAR", "MONTH", "DAY", "PI", "SUMPRODUCT",
}
_FONKSIYON_DESENI = re.compile(r"([A-Za-z_][A-Za-z0-9_.]*)\s*\(")
_TR_SAYI = re.compile(r"^[+-]?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?$")  # 1.234,56  /  12,5  /  1234
_EN_ONDALIK = re.compile(r"^[+-]?\d+\.\d+$")  # 12.5 (binlik ayırıcı değilse)
_TR_TARIH = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$")


class OfisHatasi(ValueError):
    """Word/Excel aracına verilen içerik geçersiz."""


# ---------------------------------------------------------------- ortak


def _hedef_yol(ayarlar: Ayarlar, yol: str, uzantilar: tuple[str, ...]) -> Path:
    p = guvenli_yol(yol, ayarlar)
    if p.suffix.lower() not in uzantilar:
        raise OfisHatasi(f"Dosya uzantısı {' / '.join(uzantilar)} olmalı: {p.name}")
    if p.exists() and p.is_dir():
        raise OfisHatasi(f"Bu bir klasör, dosya adı ver: {p}")
    return p


def _bos_ad(p: Path) -> Path:
    if not p.exists():
        return p
    for i in range(1, 10000):
        aday = p.with_name(f"{p.stem}_{i}{p.suffix}")
        if not aday.exists():
            return aday
    raise FileExistsError(f"Boş ad bulunamadı: {p}")


def _guvenli_kaydet(ayarlar: Ayarlar, p: Path, uzerine_yaz: bool, kaydet) -> tuple[Path, Path | None]:
    """Ezme kuralına göre son yolu seçer, gerekirse yedek alır, geçici dosyaya yazıp yerine koyar."""
    yedek = None
    if p.exists():
        if uzerine_yaz:
            yedek = yedekle(p, ayarlar)  # üzerine yazmadan önce yedek (değiştirilemez kural)
        else:
            p = _bos_ad(p)
    guvenli_yol(p, ayarlar)
    p.parent.mkdir(parents=True, exist_ok=True)
    gecici = p.with_name(f"~asistan_{os.getpid()}_{p.name}")
    kaydet(gecici)
    try:
        os.replace(gecici, p)  # aynı klasörde atomik yer değiştirme
    except PermissionError:
        # Windows'ta dosya Excel/Word'de açıksa kilitlidir. Geçici dosya silinmez; yeni adla bırakılır.
        yedek_ad = _bos_ad(p)
        os.replace(gecici, yedek_ad)
        raise OfisHatasi(f"{p.name} şu an açık/kilitli olabilir (Excel/Word'ü kapatıp tekrar dene). "
                         f"İçerik kaybolmasın diye {yedek_ad.name} adıyla kaydedildi.") from None
    return p, yedek


def _sonuc(p: Path, istenen: Path, yedek: Path | None, **ek) -> dict:
    s: dict[str, Any] = {"yol": str(p), **ek}
    if yedek:
        s["yedek"] = str(yedek)
        s["not"] = "Dosya vardı; eski hâli yedeklendi, üzerine yazıldı."
    elif p != istenen:
        s["not"] = f"Aynı adlı dosya vardı, ezilmedi; yeni ad: {p.name}"
    return s


# ---------------------------------------------------------------- Word


def _docx_satirlari(icerik: str) -> list[tuple[str, str]]:
    """Basit Markdown benzeri metni (tür, metin) listesine çevirir.

    '# ' / '## ' / '### ' başlık, '- ' / '* ' madde, '1. ' numaralı madde, boş satır paragraf ayırır.
    """
    sonuc: list[tuple[str, str]] = []
    paragraf: list[str] = []

    def bosalt():
        if paragraf:
            sonuc.append(("p", " ".join(s.strip() for s in paragraf)))
            paragraf.clear()

    for satir in icerik.replace("\r\n", "\n").split("\n"):
        s = satir.strip()
        m = re.match(r"^(#{1,3})\s+(.*)$", s)
        if not s:
            bosalt()
        elif m:
            bosalt()
            sonuc.append((f"h{len(m.group(1))}", m.group(2).strip()))
        elif re.match(r"^[-*•]\s+", s):
            bosalt()
            sonuc.append(("madde", re.sub(r"^[-*•]\s+", "", s)))
        elif re.match(r"^\d+[.)]\s+", s):
            bosalt()
            sonuc.append(("numara", re.sub(r"^\d+[.)]\s+", "", s)))
        else:
            paragraf.append(s)
    bosalt()
    return sonuc


def _kalin_ekle(paragraf, metin: str) -> None:
    """'**kalın**' parçalarını kalın yazar, gerisini düz."""
    for i, parca in enumerate(re.split(r"\*\*(.+?)\*\*", metin)):
        if parca:
            paragraf.add_run(parca).bold = (i % 2 == 1)


def _docx_hazirla(ayarlar: Ayarlar, yol: str, icerik: str, baslik: str, tablo: list | None):
    """docx_olustur ile önizlemenin ortak doğrulaması (hiçbir şeye dokunmaz)."""
    p = _hedef_yol(ayarlar, yol, (".docx",))
    if not icerik.strip() and not baslik.strip() and not tablo:
        raise OfisHatasi("Belge boş olamaz: icerik, baslik ya da tablo ver.")
    if len(icerik) > AZAMI_DOCX_METNI:
        raise OfisHatasi(f"İçerik çok uzun (en fazla {AZAMI_DOCX_METNI} karakter).")
    return p, _docx_satirlari(icerik), (_tablo_dogrula(tablo) if tablo else [])


def docx_olustur(
    ayarlar: Ayarlar,
    yol: str,
    icerik: str,
    baslik: str = "",
    tablo: list | None = None,
    uzerine_yaz: bool = False,
) -> dict:
    """Word belgesi oluşturur. icerik: '# Başlık', '- madde', '1. madde', boş satırla paragraf, **kalın**."""
    import docx
    from docx.shared import Pt

    p, satirlar, tablo_satirlari = _docx_hazirla(ayarlar, yol, icerik, baslik, tablo)

    def kaydet(hedef: Path):
        belge = docx.Document()
        stil = belge.styles["Normal"]
        stil.font.name = "Calibri"
        stil.font.size = Pt(11)
        if baslik.strip():
            belge.add_heading(baslik.strip(), level=0)
        for tur, metin in satirlar:
            if tur.startswith("h"):
                belge.add_heading(metin, level=int(tur[1]))
            elif tur == "madde":
                _kalin_ekle(belge.add_paragraph(style="List Bullet"), metin)
            elif tur == "numara":
                _kalin_ekle(belge.add_paragraph(style="List Number"), metin)
            else:
                _kalin_ekle(belge.add_paragraph(), metin)
        if tablo_satirlari:
            sutun = max(len(r) for r in tablo_satirlari)
            t = belge.add_table(rows=len(tablo_satirlari), cols=sutun)
            t.style = "Table Grid"
            for i, r in enumerate(tablo_satirlari):
                for j in range(sutun):
                    hucre = t.cell(i, j)
                    hucre.text = "" if j >= len(r) or r[j] is None else str(r[j])
                    if i == 0:
                        for run in hucre.paragraphs[0].runs:
                            run.bold = True
        belge.core_properties.title = baslik.strip()
        belge.core_properties.author = "Asistan"
        belge.save(str(hedef))

    son, yedek = _guvenli_kaydet(ayarlar, p, uzerine_yaz, kaydet)
    islem_kaydet(ayarlar, "docx_olustur", yol=son, yedek=yedek)
    return _sonuc(son, p, yedek, paragraf=len(satirlar), tablo_satiri=len(tablo_satirlari))


def docx_ozetle(ayarlar: Ayarlar, yol: str) -> dict:
    """Belgenin yapısını (başlıklar, sayılar) ve metnini verir; özeti model yazar."""
    import docx

    p = guvenli_yol(yol, ayarlar)
    if p.suffix.lower() != ".docx":
        raise OfisHatasi("Sadece .docx özetlenir (PDF/metin için dosya_oku kullan).")
    if not p.is_file():
        raise FileNotFoundError(2, "Dosya yok", str(p))
    belge = docx.Document(str(p))
    basliklar, govde = [], []
    kelime = 0
    for par in belge.paragraphs:
        metin = par.text.strip()
        if not metin:
            continue
        kelime += len(metin.split())
        stil = (par.style.name if par.style is not None else "") or ""
        if stil.startswith("Heading") or stil == "Title" or stil.startswith("Başlık"):
            basliklar.append(metin)
            govde.append(f"## {metin}")
        else:
            govde.append(metin)
    for ti, tablo in enumerate(belge.tables, 1):
        govde.append(f"[Tablo {ti}]")
        for satir in tablo.rows:
            govde.append(" | ".join(h.text.strip() for h in satir.cells))
    metin = "\n".join(govde)
    sonuc = {
        "yol": str(p),
        "basliklar": basliklar[:50],
        "paragraf_sayisi": sum(1 for x in belge.paragraphs if x.text.strip()),
        "tablo_sayisi": len(belge.tables),
        "kelime_sayisi": kelime,
        "metin": metin[:AZAMI_OZET_METNI],
        "talimat": "Bu metne dayanarak Türkçe, kısa bir özet yaz. Metinde olmayan bilgiyi ekleme.",
    }
    if len(metin) > AZAMI_OZET_METNI:
        sonuc["uyari"] = (f"Belge uzun; ilk {AZAMI_OZET_METNI} karakter verildi. Özet sadece bu kısma dayanır; "
                          "kullanıcıya bunu söyle. Devamı için dosya_oku baslangic ile okunabilir.")
    return sonuc


# ---------------------------------------------------------------- Excel: değer dönüştürme ve formül denetimi


def formul_denetle(formul: str) -> str:
    """İzin listesi dışı fonksiyon ya da dış bağlantı içeren formülü reddeder."""
    f = formul.strip()
    if not f.startswith("="):
        raise OfisHatasi("Formül '=' ile başlamalı.")
    if len(f) > 1000:
        raise OfisHatasi("Formül çok uzun.")
    if any(k in f for k in ("|", "[", "!'", "\\\\", "://")):
        # '|' DDE komutu, '[' başka dosyaya bağlantı, URL — hepsi kapalı.
        raise OfisHatasi(f"Formülde dış bağlantı/komut yasak: {f}")
    if "!" in f:
        raise OfisHatasi("Başka sayfaya başvuru şimdilik desteklenmiyor; formülü aynı sayfada kur.")
    # Tırnak içindeki metinleri fonksiyon sanmamak için çıkar.
    tirnaksiz = re.sub(r'"[^"]*"', '""', f)
    for ad in _FONKSIYON_DESENI.findall(tirnaksiz):
        if ad.upper() not in IZINLI_FORMUL_FONKSIYONLARI:
            raise OfisHatasi(f"İzin verilmeyen formül fonksiyonu: {ad}. İzinliler: "
                             + ", ".join(sorted(IZINLI_FORMUL_FONKSIYONLARI)))
    return f


def hucre_degeri(deger: Any) -> Any:
    """Modelden gelen değeri Excel hücresine uygun tipe çevirir.

    "1.234,56" → 1234.56, "3,5" → 3.5, "12" → 12, "09.12.2026" → tarih, "=SUM(B2:B5)" → denetlenmiş formül.
    Baştaki sıfır korunur ("0532..." telefon, "06100" posta kodu metin kalır).
    """
    if deger is None or isinstance(deger, (bool, int, float)):
        return deger
    if isinstance(deger, (list, dict)):
        raise OfisHatasi("Hücreye liste/nesne yazılamaz; düz değer ver.")
    s = str(deger).strip()
    if not s:
        return None
    if s.startswith("="):
        return formul_denetle(s)
    m = _TR_TARIH.match(s)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return s
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        try:
            return date.fromisoformat(s)
        except ValueError:
            return s
    if re.match(r"^[+-]?0\d", s):
        return s  # baştaki sıfır: telefon, posta kodu → metin kalır
    # "1.250" Türkçe binlik ayırıcı sayılır → 1250; "12.5" (3 haneli grup değil) ondalık → 12.5
    try:
        if _TR_SAYI.match(s):
            d = Decimal(s.replace(".", "").replace(",", "."))
            return float(d) if "," in s else int(d)
        if _EN_ONDALIK.match(s):
            return float(Decimal(s))
    except InvalidOperation:
        pass
    return s


def _tablo_dogrula(tablo: Any) -> list[list]:
    if not isinstance(tablo, list) or not tablo:
        raise OfisHatasi("Tablo, satır listelerinden oluşan bir liste olmalı: [[\"Ad\",\"Tutar\"],[\"Kira\",5000]].")
    satirlar = []
    for i, r in enumerate(tablo):
        if not isinstance(r, list):
            raise OfisHatasi(f"{i + 1}. satır liste olmalı.")
        if len(r) > AZAMI_SUTUN:
            raise OfisHatasi(f"En fazla {AZAMI_SUTUN} sütun.")
        satirlar.append(r)
    if len(satirlar) > AZAMI_SATIR + 1:
        raise OfisHatasi(f"En fazla {AZAMI_SATIR} satır.")
    return satirlar


def _evet_mi(v: Any) -> bool:
    """İç içe nesnelerde şema düzeltmesi yok: model "false" metni gönderirse True sayılmasın."""
    if isinstance(v, str):
        return v.strip().lower() in ("true", "1", "evet", "yes")
    return bool(v)


def _sayi_mi(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# ---------------------------------------------------------------- Excel: oluşturma


def _xlsx_hazirla(ayarlar: Ayarlar, yol: str, sayfalar: list):
    """xlsx_olustur ile önizlemenin ortak doğrulaması (hiçbir şeye dokunmaz)."""
    p = _hedef_yol(ayarlar, yol, (".xlsx",))
    if not isinstance(sayfalar, list) or not sayfalar:
        raise OfisHatasi("En az bir sayfa ver: [{\"ad\": \"Sayfa1\", \"basliklar\": [...], \"satirlar\": [[...]]}].")
    if len(sayfalar) > AZAMI_SAYFA:
        raise OfisHatasi(f"En fazla {AZAMI_SAYFA} sayfa.")

    hazir = []
    adlar_gorulen: set[str] = set()
    for i, sf in enumerate(sayfalar, 1):
        if not isinstance(sf, dict):
            raise OfisHatasi(f"{i}. sayfa bir nesne olmalı.")
        bilinmeyen = set(sf) - {"ad", "basliklar", "satirlar", "toplam_satiri"}
        if bilinmeyen:
            raise OfisHatasi(f"{i}. sayfada bilinmeyen alan: {', '.join(sorted(bilinmeyen))}")
        ad = re.sub(r"[\\/*?:\[\]]", "-", str(sf.get("ad") or f"Sayfa{i}"))[:31]
        if ad.lower() in adlar_gorulen:
            raise OfisHatasi(f"Aynı sayfa adı iki kez: {ad}")
        adlar_gorulen.add(ad.lower())
        basliklar = sf.get("basliklar") or []
        if not isinstance(basliklar, list):
            raise OfisHatasi(f"'{ad}' sayfasında basliklar liste olmalı.")
        satirlar = _tablo_dogrula(sf.get("satirlar") or [[]]) if sf.get("satirlar") else []
        if not basliklar and not satirlar:
            raise OfisHatasi(f"'{ad}' sayfası boş.")
        if len(basliklar) > AZAMI_SUTUN:
            raise OfisHatasi(f"En fazla {AZAMI_SUTUN} sütun.")
        degerler = [[hucre_degeri(v) for v in r] for r in satirlar]
        hazir.append((ad, [str(b) for b in basliklar], degerler, _evet_mi(sf.get("toplam_satiri"))))
    return p, hazir


def xlsx_olustur(
    ayarlar: Ayarlar,
    yol: str,
    sayfalar: list,
    uzerine_yaz: bool = False,
) -> dict:
    """Excel dosyası oluşturur.

    sayfalar: [{"ad": "Giderler", "basliklar": ["Kalem", "Tutar"], "satirlar": [["Kira", 5000], ...],
                "toplam_satiri": true}]
    '=' ile başlayan hücreler formüldür (izin listesindeki fonksiyonlar). toplam_satiri=true ise sayısal
    sütunların altına =SUM(...) eklenir; aynı toplamlar Python'da hesaplanıp sonuçta da döner.
    """
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    p, hazir = _xlsx_hazirla(ayarlar, yol, sayfalar)

    toplamlar: dict[str, dict] = {}
    formul_sayisi = 0

    def kaydet(hedef: Path):
        nonlocal formul_sayisi
        kitap = openpyxl.Workbook()
        for no, (ad, basliklar, degerler, toplam) in enumerate(hazir):
            if no == 0:
                sayfa = kitap.active  # varsayılan boş sayfa ilk sayfa olarak kullanılır
                sayfa.title = ad
            else:
                sayfa = kitap.create_sheet(ad)
            ilk = 1
            if basliklar:
                sayfa.append(basliklar)
                for h in sayfa[1]:
                    h.font = Font(bold=True)
                    h.fill = PatternFill("solid", fgColor="DDEBF7")
                sayfa.freeze_panes = "A2"
                ilk = 2
            for r in degerler:
                sayfa.append(r)
            for r in sayfa.iter_rows(min_row=ilk):
                for h in r:
                    if isinstance(h.value, date):
                        h.number_format = "DD.MM.YYYY"
                    elif isinstance(h.value, float):
                        h.number_format = "#,##0.00"
                    elif isinstance(h.value, str) and h.value.startswith("="):
                        formul_sayisi += 1
            son_veri = sayfa.max_row
            if toplam and degerler:
                sutun_sayisi = max(len(r) for r in degerler)
                sayfa_toplam = {}
                toplam_satiri = [None] * sutun_sayisi
                toplam_satiri[0] = "TOPLAM"
                for j in range(sutun_sayisi):
                    sutun = [r[j] for r in degerler if j < len(r)]
                    sayilar = [v for v in sutun if _sayi_mi(v)]
                    if j == 0 or not sayilar or len(sayilar) < sum(1 for v in sutun if v is not None):
                        continue  # metin karışık sütuna toplam konmaz
                    harf = get_column_letter(j + 1)
                    toplam_satiri[j] = f"=SUM({harf}{ilk}:{harf}{son_veri})"
                    ad_ = basliklar[j] if j < len(basliklar) else harf
                    sayfa_toplam[ad_] = round(float(sum(Decimal(str(v)) for v in sayilar)), 10)
                sayfa.append(toplam_satiri)
                for h in sayfa[sayfa.max_row]:
                    h.font = Font(bold=True)
                    if isinstance(h.value, str) and h.value.startswith("="):
                        h.number_format = "#,##0.00"
                        formul_sayisi += 1
                toplamlar[ad] = sayfa_toplam
            for j in range(1, sayfa.max_column + 1):
                uzunluk = max((len(str(h.value)) for h in sayfa[get_column_letter(j)] if h.value is not None
                               and not str(h.value).startswith("=")), default=8)
                sayfa.column_dimensions[get_column_letter(j)].width = min(60, max(8, uzunluk + 2))
        kitap.save(str(hedef))

    son, yedek = _guvenli_kaydet(ayarlar, p, uzerine_yaz, kaydet)
    islem_kaydet(ayarlar, "xlsx_olustur", yol=son, yedek=yedek, sayfa=len(hazir))
    sonuc = _sonuc(son, p, yedek, sayfalar=[{"ad": a, "satir": len(d)} for a, _, d, _ in hazir],
                   formul_sayisi=formul_sayisi)
    if toplamlar:
        sonuc["hesaplanan_toplamlar"] = toplamlar
    if formul_sayisi:
        sonuc["bilgi"] = "Formüller Excel'de açılınca hesaplanır; toplamlar Python'da ayrıca hesaplandı."
    return sonuc


# ---------------------------------------------------------------- Excel: analiz


def _sayiya(v: Any) -> Decimal | None:
    if _sayi_mi(v):
        return Decimal(str(v))
    if isinstance(v, str):
        d = hucre_degeri(v)
        if _sayi_mi(d):
            return Decimal(str(d))
    return None


def _yuvarla(d: Decimal) -> float | int:
    f = float(round(d, 6))
    return int(f) if f == int(f) and abs(f) < 1e15 else f


TOPLAM_ETIKETLERI = {"toplam", "genel toplam", "ara toplam", "total", "grand total", "subtotal", "toplamlar"}


def xlsx_analiz(
    ayarlar: Ayarlar,
    yol: str,
    sayfa: str = "",
    baslik_satiri: int = 1,
    grup_sutun: str = "",
    deger_sutun: str = "",
) -> dict:
    """Excel sayfasındaki sütunların kesin istatistiği (toplam, ortalama, min, max, sayı, boş, sık değerler).

    grup_sutun + deger_sutun verilirse gruba göre toplam/ortalama da hesaplanır (örn. kategoriye göre gider).
    """
    import openpyxl

    p = guvenli_yol(yol, ayarlar)
    if p.suffix.lower() not in (".xlsx", ".xlsm"):
        raise OfisHatasi("Sadece .xlsx/.xlsm analiz edilir (eski .xls için Excel'de .xlsx olarak kaydet).")
    if not p.is_file():
        raise FileNotFoundError(2, "Dosya yok", str(p))
    kitap = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
    formul_kitabi = openpyxl.load_workbook(str(p), read_only=True, data_only=False)
    hesaplanmamis = 0
    try:
        adlar = kitap.sheetnames
        if sayfa:
            eslesen = [a for a in adlar if sadelestir(a) == sadelestir(sayfa)]
            if not eslesen:
                raise OfisHatasi(f"Sayfa yok: {sayfa}. Sayfalar: {', '.join(adlar)}")
            ws = kitap[eslesen[0]]
        else:
            ws = kitap.worksheets[0]
        fws = formul_kitabi[ws.title]
        satirlar = []
        toplam_formullu: set[int] = set()  # =SUM(...) içeren satırlar (0 tabanlı sıra)
        for i, (r, fr) in enumerate(zip(ws.iter_rows(values_only=True), fws.iter_rows(values_only=True)), 1):
            if i > AZAMI_ANALIZ_SATIRI + baslik_satiri:
                break
            satirlar.append(list(r))
            if any(isinstance(f, str) and f.replace(" ", "").upper().startswith(("=SUM(", "=TOPLA(")) for f in fr):
                toplam_formullu.add(i - 1)
            # Formül var ama kayıtlı sonucu yok: dosya hiç Excel'de açılıp kaydedilmemiş.
            hesaplanmamis += sum(1 for v, f in zip(r, fr) if v is None and isinstance(f, str) and f.startswith("="))
    finally:
        kitap.close()
        formul_kitabi.close()

    if baslik_satiri < 0 or baslik_satiri > len(satirlar):
        raise OfisHatasi(f"baslik_satiri geçersiz (sayfada {len(satirlar)} satır var).")
    if baslik_satiri:
        ham_basliklar = satirlar[baslik_satiri - 1]
        veri = satirlar[baslik_satiri:]
    else:
        ham_basliklar = []
        veri = satirlar
    # Toplam satırları veri değildir: sayılırsa toplam iki katına çıkar (Excel'de açılıp kaydedilmiş
    # dosyada =SUM sonucu da hücrede durur). İlk hücresi "Toplam/Genel Toplam/Total" olan ya da
    # =SUM/=TOPLA formülü içeren satırlar atlanır.
    atlanan_toplam = []
    temiz_veri = []
    for sira, r in enumerate(veri, start=baslik_satiri):
        ilk = next((v for v in r if v not in (None, "")), None)
        etiket = sadelestir(str(ilk)).strip().rstrip(":").strip() if isinstance(ilk, str) else ""
        if sira in toplam_formullu or etiket in TOPLAM_ETIKETLERI:
            if any(v not in (None, "") for v in r):
                atlanan_toplam.append(sira + 1)
            continue
        temiz_veri.append(r)
    veri = [r for r in temiz_veri if any(v not in (None, "") for v in r)]
    genislik = max([len(ham_basliklar)] + [len(r) for r in veri] + [0])
    basliklar = []
    for j in range(genislik):
        b = ham_basliklar[j] if j < len(ham_basliklar) else None
        basliklar.append(str(b).strip() if b not in (None, "") else f"Sütun{j + 1}")

    sutunlar = []
    for j, ad in enumerate(basliklar):
        degerler = [r[j] if j < len(r) else None for r in veri]
        dolu = [v for v in degerler if v not in (None, "")]
        sayilar = [d for d in (_sayiya(v) for v in dolu) if d is not None]
        bilgi: dict[str, Any] = {"ad": ad, "dolu": len(dolu), "bos": len(degerler) - len(dolu)}
        if sayilar and len(sayilar) >= 0.8 * len(dolu):
            toplam = sum(sayilar, Decimal(0))
            bilgi.update(tur="sayi", toplam=_yuvarla(toplam), ortalama=_yuvarla(toplam / len(sayilar)),
                         en_kucuk=_yuvarla(min(sayilar)), en_buyuk=_yuvarla(max(sayilar)), sayi_adedi=len(sayilar))
            if len(sayilar) < len(dolu):
                bilgi["uyari"] = f"{len(dolu) - len(sayilar)} hücre sayı değil, hesaba katılmadı."
        elif dolu and all(isinstance(v, (date, datetime)) for v in dolu):
            gunler = [v.date() if isinstance(v, datetime) else v for v in dolu]
            bilgi.update(tur="tarih", ilk=min(gunler).isoformat(), son=max(gunler).isoformat())
        else:
            sayac = Counter(str(v).strip() for v in dolu)
            bilgi.update(tur="metin", farkli=len(sayac), en_sik=dict(sayac.most_common(5)))
        sutunlar.append(bilgi)

    sonuc: dict[str, Any] = {
        "yol": str(p), "sayfa": ws.title, "sayfalar": adlar, "satir_sayisi": len(veri), "sutunlar": sutunlar,
    }
    if atlanan_toplam:
        sonuc["toplam_satiri_atlandi"] = (f"{', '.join(map(str, atlanan_toplam[:10]))}. satır toplam satırı "
                                          "olduğu için hesaba katılmadı (iki kez sayılmasın).")
    if len(satirlar) > AZAMI_ANALIZ_SATIRI:
        sonuc["uyari"] = f"İlk {AZAMI_ANALIZ_SATIRI} satır analiz edildi."
    if hesaplanmamis:
        sonuc["bilgi"] = (f"{hesaplanmamis} formül hücresinin sonucu dosyada kayıtlı değil (dosya Excel'de hiç açılıp "
                          "kaydedilmemiş); bu hücreler boş sayıldı. Kullanıcı dosyayı Excel'de açıp kaydederse düzelir.")

    if grup_sutun or deger_sutun:
        if not (grup_sutun and deger_sutun):
            raise OfisHatasi("Gruplama için hem grup_sutun hem deger_sutun ver.")

        def bul(ad: str) -> int:
            for j, b in enumerate(basliklar):
                if sadelestir(b) == sadelestir(ad):
                    return j
            raise OfisHatasi(f"Sütun yok: {ad}. Sütunlar: {', '.join(basliklar)}")

        gj, dj = bul(grup_sutun), bul(deger_sutun)
        gruplar: dict[str, list[Decimal]] = {}
        atlanan = 0
        for r in veri:
            g = r[gj] if gj < len(r) else None
            d = _sayiya(r[dj]) if dj < len(r) else None
            if d is None:
                atlanan += 1
                continue
            anahtar = "(boş)" if g in (None, "") else str(g).strip()
            gruplar.setdefault(anahtar, []).append(d)
        sirali = sorted(gruplar.items(), key=lambda kv: sum(kv[1]), reverse=True)
        sonuc["gruplar"] = [
            {"grup": k, "toplam": _yuvarla(sum(v, Decimal(0))), "adet": len(v),
             "ortalama": _yuvarla(sum(v, Decimal(0)) / len(v))}
            for k, v in sirali[:100]
        ]
        sonuc["grup_genel_toplam"] = _yuvarla(sum((sum(v, Decimal(0)) for v in gruplar.values()), Decimal(0)))
        if atlanan:
            sonuc["grup_uyari"] = f"{atlanan} satırda değer sayı değildi, atlandı."
    return sonuc


# ---------------------------------------------------------------- onay önizlemesi


def yazma_onizleme_satiri(ayarlar: Ayarlar, p: Path, uzerine_yaz: bool) -> tuple[str, Path]:
    """Onay kutusu için: dosya nereye yazılacak, var olana ne olacak (ezme kuralı _guvenli_kaydet ile aynı).
    Hiçbir şeye dokunmaz. (açıklama, gerçekte yazılacak yol) döner."""
    if not p.exists():
        return f"Yeni dosya oluşturulacak: {p}", p
    if uzerine_yaz:
        return (f"{p.name} zaten var: eski hâli yedeklenip ({ayarlar.yedek_dizini}) üzerine yazılacak.", p)
    son = _bos_ad(p)
    return f"{p.name} zaten var: ezilmeyecek, {son.name} adıyla yeni dosya oluşturulacak.", son


def docx_olustur_onizleme(ayarlar: Ayarlar, argumanlar: dict) -> dict:
    p, satirlar, tablo_satirlari = _docx_hazirla(
        ayarlar, argumanlar["yol"], argumanlar.get("icerik", ""), argumanlar.get("baslik", ""),
        argumanlar.get("tablo"))
    baslik, son = yazma_onizleme_satiri(ayarlar, p, bool(argumanlar.get("uzerine_yaz")))
    basliklar = [m for t, m in satirlar if t.startswith("h")]
    bilgi = [f"Kaydedilecek yer: {son}",
             f"{len(satirlar)} paragraf/madde" + (f", {len(tablo_satirlari)} satırlık tablo" if tablo_satirlari else "")]
    if argumanlar.get("baslik", "").strip():
        bilgi.append(f"Belge başlığı: {argumanlar['baslik'].strip()}")
    bilgi += [f"Bölüm: {b}" for b in basliklar[:20]]
    return {"baslik": baslik, "satirlar": bilgi, "fazlasi": max(0, len(basliklar) - 20), "birim": "bölüm"}


def xlsx_olustur_onizleme(ayarlar: Ayarlar, argumanlar: dict) -> dict:
    p, hazir = _xlsx_hazirla(ayarlar, argumanlar["yol"], argumanlar["sayfalar"])
    baslik, son = yazma_onizleme_satiri(ayarlar, p, bool(argumanlar.get("uzerine_yaz")))
    bilgi = [f"Kaydedilecek yer: {son}"]
    for ad, basliklar, degerler, toplam in hazir:
        formul = sum(1 for r in degerler for v in r if isinstance(v, str) and v.startswith("="))
        parca = [f"{len(degerler)} satır", f"{len(basliklar)} sütun" if basliklar else "başlıksız"]
        if formul:
            parca.append(f"{formul} formül")
        if toplam:
            parca.append("altta toplam satırı")
        bilgi.append(f"Sayfa “{ad}”: " + ", ".join(parca) + (f" — {', '.join(basliklar[:8])}" if basliklar else ""))
    return {"baslik": baslik, "satirlar": bilgi, "fazlasi": 0}


# ---------------------------------------------------------------- kayıt


def _sema(ozellikler: dict, zorunlu: list[str]) -> dict:
    return {"type": "object", "properties": ozellikler, "required": zorunlu}


# false (varsayılan): var olan dosya ezilmez, yeni ad verilir. true: eskisi yedeklenip üzerine yazılır.
_UZERINE = {"type": "boolean", "description": "sadece kullanıcı isterse true"}


def ofis_araclari() -> list[Arac]:
    return [
        Arac("docx_olustur",
             "Word belgesi oluşturur. icerik: '# Başlık', '## Alt', '- madde', '1. madde', **kalın**. "
             "tablo: satır listeleri, ilk satır başlık.",
             docx_olustur,
             _sema({"yol": {"type": "string"},
                    "icerik": {"type": "string"}, "baslik": {"type": "string"},
                    "tablo": {"type": "array", "items": {"type": "array"}}, "uzerine_yaz": _UZERINE},
                   ["yol", "icerik"]),
             degistirir=True, onizleme=docx_olustur_onizleme),
        Arac("docx_ozetle",
             "Word belgesinin başlıkları ve metni; özeti sen yaz.",
             docx_ozetle,
             _sema({"yol": {"type": "string"}}, ["yol"])),
        Arac("xlsx_analiz",
             "Excel sütunlarının KESİN istatistiği (toplam, ortalama...); grup_sutun+deger_sutun: gruba göre toplam. "
             "Excel sayılarını kafadan toplama.",
             xlsx_analiz,
             _sema({"yol": {"type": "string"}, "sayfa": {"type": "string"},
                    "baslik_satiri": {"type": "integer", "description": "0=başlık yok"},
                    "grup_sutun": {"type": "string"}, "deger_sutun": {"type": "string"}}, ["yol"])),
        Arac("xlsx_olustur",
             "Excel oluşturur. sayfalar: [{\"ad\":\"Giderler\",\"basliklar\":[\"Kalem\",\"Tutar\"],"
             "\"satirlar\":[[\"Kira\",5000]],\"toplam_satiri\":true}]. '=' ile başlayan hücre formül (SUM...). "
             "Sayılar sayı olsun.",
             xlsx_olustur,
             _sema({"yol": {"type": "string"},
                    "sayfalar": {"type": "array", "items": {"type": "object"}}, "uzerine_yaz": _UZERINE},
                   ["yol", "sayfalar"]),
             degistirir=True, onizleme=xlsx_olustur_onizleme),
    ]
