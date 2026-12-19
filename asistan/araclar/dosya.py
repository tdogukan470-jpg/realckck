"""Dosya araçları: listele, ara, oku, taşı, silme isteği (= _silinecek'e taşı), klasör düzeni.

Güvenlik (değiştirilemez):
- Her yol guvenli_yol() üzerinden geçer: sadece izinli klasörler, asistanın kendi klasörü kapalı.
- DOSYA SİLME YOK. Bu modülde os.remove / unlink / rmtree çağrısı yoktur; "sil" isteği
  dosyayı izinli kökteki `_silinecek` klasörüne taşır ve nereden geldiğini kayda yazar.
- Taşımada hedef varsa ezilmez; ada _1, _2 eklenir.
- Kısayollar (symlink/junction) gezinmede izlenmez ve listelenmez.
- Her değişiklik işlem loguna yazılır.

Linux'ta pytest ile test edildi; Windows PC'de test EDİLMEDİ.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import secrets
import shutil
import stat
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from ..config import Ayarlar
from ..guvenlik import IzinHatasi, _coz, guvenli_yol, icinde_mi
from ..islem_log import islem_kaydet
from .kayit import Arac

AZAMI_OKUMA_BAYT = 50 * 1024 * 1024  # 50 MB üstü dosyalar okunmaz
# dosya_oku bir seferde en fazla bu kadar karakter döndürür. Modele giden araç sonucu en fazla
# 6000 karakter (ajan.AZAMI_SONUC_KARAKTER, 8192 token bağlam için); JSON kaçışları ve diğer alanlarla
# birlikte sığsın diye 4000. Daha uzun dosyalar "sonraki_baslangic" ile parça parça okunur.
AZAMI_METIN = 4000
AZAMI_ICERIK_ARAMA_BAYT = 2 * 1024 * 1024  # içerikte aramada 2 MB üstü metin dosyası atlanır
AZAMI_PLAN_GOSTER = 40  # düzen önerisinde modele gösterilen en fazla dosya (tamamı yine uygulanır)
AZAMI_GEZINTI = 50000  # bir aramada en fazla bu kadar öğeye bakılır
SILINECEK_KAYIT = "_kayit.jsonl"
AZAMI_BEKLEYEN_GOSTER = 50  # _silinecek listesinde / hata mesajında gösterilen en fazla kayıt
ONERI_GECERLILIK_SN = 24 * 3600  # düzen önerisi 24 saat sonra geçersiz (yeni öneri istenir)
ONAY_ONIZLEME_SATIR = 200  # onay kutusunda gösterilen en fazla taşıma satırı
_ONERI_KIMLIK = re.compile(r"^[0-9a-f]{8}$")

METIN_UZANTILARI = {".txt", ".md", ".csv", ".log", ".json", ".ini", ".xml", ".yaml", ".yml", ".py", ".bat"}
OKUNABILIR = METIN_UZANTILARI | {".pdf", ".docx", ".xlsx", ".xlsm"}

# Windows'un kendi klasörleri: gezinmede atlanır.
SISTEM_ADLARI = {"$recycle.bin", "system volume information", "recycler", "$windows.~bt", "$windows.~ws"}

KATEGORILER: dict[str, set[str]] = {
    "Belgeler": {".doc", ".docx", ".odt", ".rtf", ".txt", ".md"},
    "PDF": {".pdf"},
    "Tablolar": {".xls", ".xlsx", ".xlsm", ".ods", ".csv"},
    "Sunumlar": {".ppt", ".pptx", ".odp"},
    "Resimler": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".heic", ".tif", ".tiff"},
    "Videolar": {".mp4", ".mkv", ".avi", ".mov", ".wmv"},
    "Muzik": {".mp3", ".wav", ".flac", ".m4a", ".ogg"},
    "Arsivler": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Cizimler": {".dwg", ".dxf", ".ncz", ".kml", ".kmz", ".shp", ".netcad"},
    "Kurulumlar": {".exe", ".msi"},
}

_TR_DONUSUM = str.maketrans(
    {"İ": "i", "I": "i", "ı": "i", "Ç": "c", "ç": "c", "Ğ": "g", "ğ": "g",
     "Ö": "o", "ö": "o", "Ş": "s", "ş": "s", "Ü": "u", "ü": "u"}
)


def sadelestir(metin: str) -> str:
    """Aramada büyük/küçük harf ve Türkçe karakter farkını yok say: 'ÖDEV' ~ 'odev', 'İş' ~ 'is'."""
    return metin.translate(_TR_DONUSUM).lower()


# ---------------------------------------------------------------- yardımcılar


def _yasakli_mi(yol: Path, ayarlar: Ayarlar) -> bool:
    s = str(yol)
    return any(icinde_mi(s, str(_coz(y))) for y in ayarlar.yasakli_klasorler)


def _gizli_mi(giris: os.DirEntry) -> bool:
    ad = giris.name
    if ad.lower() in SISTEM_ADLARI or ad.startswith(".") or ad.lower() == "desktop.ini":
        return True
    try:
        nitelik = getattr(giris.stat(follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return True
    gizli = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 2) | getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 4)
    return bool(nitelik & gizli)


def _kisayol_mi(giris: os.DirEntry) -> bool:
    try:
        if giris.is_symlink():
            return True
        # Windows junction'ları is_symlink() ile görünmeyebilir.
        return bool(getattr(os.path, "isjunction", lambda _: False)(giris.path))
    except OSError:
        return True


def _boyut_metni(bayt: int) -> str:
    for birim in ("B", "KB", "MB", "GB"):
        if bayt < 1024 or birim == "GB":
            return f"{bayt:.0f} {birim}" if birim == "B" else f"{bayt:.1f} {birim}"
        bayt /= 1024
    return f"{bayt} B"


def _bilgi(p: Path, st: os.stat_result | None = None) -> dict:
    st = st or p.stat()
    klasor = stat.S_ISDIR(st.st_mode)
    d = {
        "ad": p.name,
        "yol": str(p),
        "tur": "klasor" if klasor else "dosya",
        "degistirilme": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
    }
    if not klasor:
        d["boyut"] = _boyut_metni(st.st_size)
    return d


def _gez(kok: Path, ayarlar: Ayarlar, derinlik: int, gizli_dahil: bool = False) -> Iterator[tuple[Path, os.DirEntry, int]]:
    """Klasörü derinlik sınırıyla gezer; kısayolları, yasaklı ve sistem klasörlerini atlar."""
    yigin: list[tuple[Path, int]] = [(kok, 0)]
    while yigin:
        klasor, d = yigin.pop()
        try:
            girisler = sorted(os.scandir(klasor), key=lambda g: g.name.lower())
        except (PermissionError, FileNotFoundError, NotADirectoryError, OSError):
            continue
        alt_klasorler = []
        for g in girisler:
            if _kisayol_mi(g) or (not gizli_dahil and _gizli_mi(g)):
                continue
            p = Path(g.path)
            if _yasakli_mi(p, ayarlar):
                continue
            yield p, g, d
            try:
                if g.is_dir(follow_symlinks=False) and d + 1 < derinlik:
                    alt_klasorler.append((p, d + 1))
            except OSError:
                continue
        yigin.extend(reversed(alt_klasorler))


def _klasor_olmali(p: Path) -> None:
    if not p.exists():
        raise FileNotFoundError(2, "Klasör yok", str(p))
    if not p.is_dir():
        raise NotADirectoryError(f"Bu bir klasör değil: {p}")


def _bos_ad(hedef: Path) -> Path:
    """Hedef varsa ezmemek için 'ad_1.uzanti', 'ad_2.uzanti'... dener."""
    if not hedef.exists():
        return hedef
    for i in range(1, 10000):
        aday = hedef.with_name(f"{hedef.stem}_{i}{hedef.suffix}")
        if not aday.exists():
            return aday
    raise FileExistsError(f"Boş ad bulunamadı: {hedef}")


def _izinli_kok(p: Path, ayarlar: Ayarlar) -> Path:
    """Yolu içeren en derin izinli klasör."""
    adaylar = [_coz(k) for k in ayarlar.izinli_klasorler if icinde_mi(str(p), str(_coz(k)))]
    if not adaylar:
        raise IzinHatasi(f"İzinli klasörlerin dışında: {p}")
    return max(adaylar, key=lambda k: len(str(k)))


def _silinecek_mi(p: Path, ayarlar: Ayarlar) -> bool:
    ad = ayarlar.silinecek_klasor_adi.lower()
    return any(parca.lower() == ad for parca in p.parts)


# ---------------------------------------------------------------- okuma araçları


def dosya_listele(ayarlar: Ayarlar, yol: str, gizli_dahil: bool = False, azami: int = 200) -> dict:
    p = guvenli_yol(yol, ayarlar)
    _klasor_olmali(p)
    ogeler = []
    toplam = 0
    for alt, giris, _ in _gez(p, ayarlar, derinlik=1, gizli_dahil=gizli_dahil):
        toplam += 1
        if len(ogeler) < azami:
            try:
                ogeler.append(_bilgi(alt, giris.stat(follow_symlinks=False)))
            except OSError:
                continue
    ogeler.sort(key=lambda o: (o["tur"] != "klasor", o["ad"].lower()))
    sonuc = {"klasor": str(p), "toplam": toplam, "gosterilen": len(ogeler), "ogeler": ogeler}
    if p.name.lower() == ayarlar.silinecek_klasor_adi.lower() and (p / SILINECEK_KAYIT).is_file():
        # _silinecek'in kendisi listelenince: her dosyanın asıl yeri (geri almak için).
        bekleyen = _bekleyenler(p)
        sonuc["geri_alinabilir"] = [_bekleyen_ozeti(k) for k in bekleyen[:AZAMI_BEKLEYEN_GOSTER]]
        sonuc["geri_alinabilir_toplam"] = len(bekleyen)
    return sonuc


def _metin_dosyasi_oku(p: Path) -> str:
    ham = p.read_bytes()
    # Türkçe Windows'ta eski dosyalar çoğunlukla cp1254 (Windows-1254) kodludur.
    for kodlama in ("utf-8-sig", "cp1254"):
        try:
            return ham.decode(kodlama)
        except UnicodeDecodeError:
            continue
    return ham.decode("utf-8", errors="replace")


def _pdf_oku(p: Path, gereken: int = AZAMI_METIN) -> tuple[str, dict]:
    """Sayfa sayfa metin çıkarır; `gereken` karakteri aşınca durur (büyük PDF'te hepsini okumamak için).
    Durduysa ve sonraki sayfalar varsa ek["eksik_sayfa"] True olur."""
    from pypdf import PdfReader

    okuyucu = PdfReader(str(p))
    if okuyucu.is_encrypted:
        try:
            okuyucu.decrypt("")
        except Exception as e:
            raise ValueError("PDF şifreli, okunamadı.") from e
    parcalar = []
    for i, sayfa in enumerate(okuyucu.pages, 1):
        metin = (sayfa.extract_text() or "").strip()
        if metin:
            parcalar.append(f"--- Sayfa {i} ---\n{metin}")
        if sum(len(x) + 2 for x in parcalar) > gereken and i < len(okuyucu.pages):
            ek_kalan = True
            break
    else:
        ek_kalan = False
    ek: dict[str, Any] = {"sayfa_sayisi": len(okuyucu.pages)}
    if ek_kalan:
        ek["eksik_sayfa"] = True
    if not parcalar:
        ek["uyari"] = "PDF'te metin bulunamadı (taranmış/resim PDF olabilir; OCR yok)."
    return "\n\n".join(parcalar), ek


def _docx_oku(p: Path) -> tuple[str, dict]:
    import docx

    belge = docx.Document(str(p))
    satirlar = [par.text for par in belge.paragraphs if par.text.strip()]
    for t_no, tablo in enumerate(belge.tables, 1):
        satirlar.append(f"--- Tablo {t_no} ---")
        for satir in tablo.rows:
            hucreler = []
            for h in satir.cells:
                m = h.text.strip()
                if not hucreler or hucreler[-1] != m:  # birleşik hücre tekrarını at
                    hucreler.append(m)
            satirlar.append(" | ".join(hucreler))
    return "\n".join(satirlar), {"paragraf": len(belge.paragraphs), "tablo": len(belge.tables)}


def _xlsx_oku(p: Path, azami_satir: int = 200) -> tuple[str, dict]:
    import openpyxl

    kitap = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
    try:
        parcalar = []
        sayfalar = []
        for sayfa in kitap.worksheets:
            sayfalar.append(sayfa.title)
            satirlar = [f"--- Sayfa: {sayfa.title} ---"]
            for i, satir in enumerate(sayfa.iter_rows(values_only=True)):
                if i >= azami_satir:
                    satirlar.append(f"...[ilk {azami_satir} satır gösterildi]")
                    break
                if all(v is None for v in satir):
                    continue
                satirlar.append(" | ".join("" if v is None else str(v) for v in satir).rstrip(" |"))
            parcalar.append("\n".join(satirlar))
        # data_only: formüllerin son kaydedilmiş değeri okunur; Excel'de hiç açılmamış dosyada boş olabilir.
        return "\n\n".join(parcalar), {"sayfalar": sayfalar}
    finally:
        kitap.close()


def okunacak_dosya(ayarlar: Ayarlar, yol: str) -> Path:
    """Okuma araçları için ortak denetim: izinli yol, var, klasör değil, boyut sınırı içinde."""
    p = guvenli_yol(yol, ayarlar)
    if not p.exists():
        raise FileNotFoundError(2, "Dosya yok", str(p))
    if p.is_dir():
        raise IsADirectoryError(f"Bu bir klasör; içeriği için dosya_listele kullan: {p}")
    boyut = p.stat().st_size
    if boyut > AZAMI_OKUMA_BAYT:
        raise ValueError(f"Dosya çok büyük ({_boyut_metni(boyut)}); en fazla {_boyut_metni(AZAMI_OKUMA_BAYT)} okunur.")
    return p


def metin_cikar(p: Path, gereken: int = AZAMI_METIN) -> tuple[str, dict]:
    """Dosyanın düz metni + ek bilgi. PDF'te `gereken` karakter okununca durulur
    (o zaman ek["eksik_sayfa"] True olur); diğer türlerde dosyanın tamamı okunur."""
    uz = p.suffix.lower()
    if uz in METIN_UZANTILARI:
        return _metin_dosyasi_oku(p), {}
    if uz == ".pdf":
        return _pdf_oku(p, gereken=gereken)
    if uz == ".docx":
        return _docx_oku(p)
    if uz in (".xlsx", ".xlsm"):
        return _xlsx_oku(p)
    if uz in (".doc", ".xls"):
        raise ValueError(f"Eski {uz} biçimi okunamıyor; dosyayı Word/Excel'de açıp {uz}x olarak kaydet.")
    raise ValueError(f"Bu tür okunamıyor: {uz or '(uzantısız)'}. Okunabilenler: {', '.join(sorted(OKUNABILIR))}")


def dosya_oku(ayarlar: Ayarlar, yol: str, baslangic: int = 0) -> dict:
    p = okunacak_dosya(ayarlar, yol)
    uz = p.suffix.lower()
    metin, ek = metin_cikar(p, gereken=max(0, baslangic) + AZAMI_METIN)
    baslangic = max(0, baslangic)
    parca = metin[baslangic : baslangic + AZAMI_METIN]
    eksik_sayfa = ek.pop("eksik_sayfa", False)
    devami = baslangic + AZAMI_METIN < len(metin) or eksik_sayfa
    sonuc: dict[str, Any] = {"yol": str(p), "tur": uz.lstrip(".")}
    # Devam bilgisi metinden ÖNCE: sonuç bir yerde kesilse bile model "devamı var"ı görsün.
    if devami:
        sonuc["devami_var"] = True
        sonuc["sonraki_baslangic"] = baslangic + len(parca)
        sonuc["okunan_aralik"] = f"{baslangic}-{baslangic + len(parca)}"
        sonuc["talimat"] = ("Dosyanın sadece bir kısmı okundu. Tamamı gerekiyorsa dosya_oku'yu "
                            "baslangic=sonraki_baslangic ile tekrar çağır.")
    if eksik_sayfa:
        sonuc["toplam_karakter"] = f"en az {len(metin)} (PDF'in hepsi henüz okunmadı)"
    else:
        sonuc["toplam_karakter"] = len(metin)
    sonuc.update(ek)
    sonuc["metin"] = parca
    return sonuc


def dosya_ara(
    ayarlar: Ayarlar,
    klasor: str,
    ad: str = "",
    uzanti: str = "",
    icerik: str = "",
    derinlik: int = 6,
    azami: int = 50,
) -> dict:
    """Ada (parça ya da * ? deseni), uzantıya ve/veya metin dosyası içeriğine göre arar."""
    kok = guvenli_yol(klasor, ayarlar)
    _klasor_olmali(kok)
    if not (ad.strip() or uzanti.strip() or icerik.strip()):
        raise ValueError("En az birini ver: ad, uzanti ya da icerik.")
    derinlik = min(max(derinlik, 1), 20)
    azami = min(max(azami, 1), 500)
    ad_s = sadelestir(ad.strip())
    desenli = any(c in ad_s for c in "*?")
    uzantilar = {
        ("." + u.strip().lstrip(".")).lower() for u in uzanti.replace(";", ",").split(",") if u.strip()
    }
    icerik_s = sadelestir(icerik.strip())

    bulunanlar = []
    bakilan = 0
    yarim_kaldi = False
    for p, giris, _ in _gez(kok, ayarlar, derinlik):
        bakilan += 1
        if bakilan > AZAMI_GEZINTI:
            yarim_kaldi = True
            break
        try:
            klasor_mu = giris.is_dir(follow_symlinks=False)
        except OSError:
            continue
        if klasor_mu and (uzantilar or icerik_s):
            continue
        if _silinecek_mi(p.relative_to(kok), ayarlar):
            continue
        ad_kucuk = sadelestir(p.name)
        if ad_s:
            if desenli and not fnmatch.fnmatchcase(ad_kucuk, ad_s):
                continue
            if not desenli and ad_s not in ad_kucuk:
                continue
        if uzantilar and p.suffix.lower() not in uzantilar:
            continue
        eslesen_satir = None
        if icerik_s:
            if p.suffix.lower() not in METIN_UZANTILARI:
                continue
            try:
                if giris.stat().st_size > AZAMI_ICERIK_ARAMA_BAYT:
                    continue
                for satir in _metin_dosyasi_oku(p).splitlines():
                    if icerik_s in sadelestir(satir):
                        eslesen_satir = satir.strip()[:200]
                        break
            except OSError:
                continue
            if eslesen_satir is None:
                continue
        try:
            b = _bilgi(p, giris.stat(follow_symlinks=False))
        except OSError:
            continue
        if eslesen_satir is not None:
            b["eslesen_satir"] = eslesen_satir
        bulunanlar.append(b)
        if len(bulunanlar) >= azami:
            yarim_kaldi = True
            break
    sonuc = {"klasor": str(kok), "bulunan": len(bulunanlar), "sonuclar": bulunanlar}
    if icerik_s:
        sonuc["not"] = "İçerik araması sadece metin dosyalarında (txt, md, csv...) yapılır; Word/PDF/Excel için dosya_oku kullan."
    if yarim_kaldi:
        sonuc["uyari"] = "Sınır doldu, tüm sonuçlar gösterilmedi; aramayı daralt."
    return sonuc


# ---------------------------------------------------------------- değiştiren araçlar


def _tasi(kaynak: Path, hedef: Path, ayarlar: Ayarlar, islem: str, **detay) -> Path:
    """İç taşıma: hedef ezilmez, üst klasörler açılır, loglanır. İki yol da önceden denetlenmiş olmalı."""
    hedef = _bos_ad(hedef)
    hedef.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(kaynak), str(hedef))
    islem_kaydet(ayarlar, islem, kaynak=kaynak, hedef=hedef, **detay)
    return hedef


def dosya_tasi(ayarlar: Ayarlar, kaynak: str, hedef: str) -> dict:
    """Dosya ya da klasörü taşır / yeniden adlandırır. Hedef var olan bir klasörse içine taşır."""
    k = guvenli_yol(kaynak, ayarlar)
    if not k.exists():
        raise FileNotFoundError(2, "Kaynak yok", str(k))
    h = guvenli_yol(hedef, ayarlar)
    if h.is_dir():
        h = h / k.name
        guvenli_yol(h, ayarlar)
    if k in [_coz(x) for x in ayarlar.izinli_klasorler]:
        raise IzinHatasi(f"İzinli kök klasörün kendisi taşınamaz: {k}")
    if os.path.normcase(str(h)) == os.path.normcase(str(k)):
        raise ValueError("Kaynak ve hedef aynı.")
    if k.is_dir() and icinde_mi(str(h), str(k)):
        raise ValueError("Klasör kendi içine taşınamaz.")
    if _silinecek_mi(h, ayarlar) and not _silinecek_mi(k, ayarlar):
        raise ValueError("_silinecek klasörüne taşımak için dosya_sil_istegi aracını kullan.")
    istenen = h
    gercek = _tasi(k, h, ayarlar, "dosya_tasi")
    sonuc = {"kaynak": str(k), "hedef": str(gercek)}
    if gercek != istenen:
        sonuc["not"] = f"Hedefte aynı adlı dosya vardı, ezilmedi; yeni ad verildi: {gercek.name}"
    return sonuc


def dosya_sil_istegi(ayarlar: Ayarlar, yol: str, neden: str = "") -> dict:
    """Silme YOK: dosyayı izinli kökteki _silinecek klasörüne, aynı alt yol yapısıyla taşır."""
    p = guvenli_yol(yol, ayarlar)
    if not p.exists():
        raise FileNotFoundError(2, "Dosya yok", str(p))
    kok = _izinli_kok(p, ayarlar)
    if p == kok:
        raise IzinHatasi(f"İzinli kök klasörün kendisi kaldırılamaz: {p}")
    if _silinecek_mi(p.relative_to(kok), ayarlar):
        raise ValueError("Bu zaten _silinecek klasöründe. Kalıcı silmeyi Doğukan kendisi yapar.")
    cop = kok / ayarlar.silinecek_klasor_adi
    hedef = cop / p.relative_to(kok)
    guvenli_yol(hedef, ayarlar)
    gercek = _tasi(p, hedef, ayarlar, "dosya_sil_istegi", neden=neden)
    # Geri almak için: nereden nereye taşındığının kaydı _silinecek içinde de tutulur.
    with open(cop / SILINECEK_KAYIT, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"zaman": datetime.now().isoformat(timespec="seconds"),
                            "asil_yer": str(p), "simdiki_yer": str(gercek), "neden": neden},
                           ensure_ascii=False) + "\n")
    return {
        "asil_yer": str(p),
        "simdiki_yer": str(gercek),
        "mesaj": f"Silinmedi; {cop} klasörüne taşındı. Kalıcı silmeyi kullanıcı kendisi yapar.",
    }


# ---------------------------------------------------------------- _silinecek'ten geri alma


def _kayitlari_oku(cop: Path) -> list[dict]:
    """_kayit.jsonl satırları (bozuk satırlar atlanır; kayıt elle düzenlenmiş olabilir)."""
    satirlar = []
    try:
        metin = (cop / SILINECEK_KAYIT).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []
    for satir in metin.splitlines():
        try:
            k = json.loads(satir)
        except ValueError:
            continue
        if isinstance(k, dict) and isinstance(k.get("simdiki_yer"), str):
            satirlar.append(k)
    return satirlar


def _bekleyenler(cop: Path) -> list[dict]:
    """Henüz geri alınmamış ve dosyası hâlâ _silinecek'te duran kayıtlar, en yenisi önce.

    Kayıt sadece sona eklenir (yeniden yazılmaz): geri alma ayrı bir satır olarak yazılır
    ({"islem": "geri_alindi", "simdiki_yer": ...}). Aynı yere sonradan yeniden silinen dosya
    olabilir, bu yüzden satırlar sırayla işlenir: geri alma satırı o ana kadarki kaydı kapatır."""
    acik: dict[str, tuple[int, dict]] = {}
    for sira, k in enumerate(_kayitlari_oku(cop)):
        anahtar = os.path.normcase(k["simdiki_yer"])
        if k.get("islem") == "geri_alindi":
            acik.pop(anahtar, None)
        elif isinstance(k.get("asil_yer"), str):
            acik[anahtar] = (sira, k)
    # Zaman saniye çözünürlüğünde; aynı saniyedeki kayıtlarda dosyadaki sıra belirler.
    kalan = sorted((v for v in acik.values() if os.path.lexists(v[1]["simdiki_yer"])),
                   key=lambda v: (str(v[1].get("zaman", "")), v[0]), reverse=True)
    return [k for _, k in kalan]


def _bekleyen_ozeti(k: dict) -> dict:
    o = {"simdiki_yer": k["simdiki_yer"], "asil_yer": k["asil_yer"], "zaman": k.get("zaman", "")}
    if k.get("neden"):
        o["neden"] = k["neden"]
    return o


def _geri_alma_plani(ayarlar: Ayarlar, yol: str) -> tuple[Path, Path, Path, dict | None]:
    """(şimdiki yer, asıl yer, _silinecek klasörü, kayıt) bulur. Hiçbir şeye dokunmaz."""
    p = guvenli_yol(yol, ayarlar)
    kok = _izinli_kok(p, ayarlar)
    cop = kok / ayarlar.silinecek_klasor_adi
    bekleyen = _bekleyenler(cop)
    if _silinecek_mi(p.relative_to(kok), ayarlar):
        if _ayni_yol(p, cop):
            raise ValueError("_silinecek klasörünün kendisi geri alınamaz; içindeki bir dosyayı ver.")
        if not os.path.lexists(p):
            raise FileNotFoundError(2, "_silinecek içinde böyle bir dosya yok", str(p))
        kayit = next((k for k in bekleyen if _ayni_yol(k["simdiki_yer"], p)), None)
        if kayit is not None:
            asil = Path(kayit["asil_yer"])
        elif icinde_mi(str(p), str(cop)):
            # Kayıt yok (elle konmuş ya da silinmiş bir klasörün içinden tek dosya): aynı alt yol.
            asil = kok / p.relative_to(cop)
        else:
            raise ValueError(f"Bu dosyanın asıl yeri bilinmiyor: {p}")
        return p, asil, cop, kayit
    # Asıl yer verildi: o yerden silinen en yeni kayıt.
    kayit = next((k for k in bekleyen if _ayni_yol(k["asil_yer"], p)), None)
    if kayit is None:
        ornek = "; ".join(f"{k['asil_yer']} (şimdi: {k['simdiki_yer']})" for k in bekleyen[:10])
        raise FileNotFoundError(
            2, "Bu yerden silinmiş ve hâlâ _silinecek'te duran dosya yok. "
               + (f"Geri alınabilecekler: {ornek}" if ornek else f"{cop} boş ya da kayıt yok."), str(p))
    return Path(kayit["simdiki_yer"]), Path(kayit["asil_yer"]), cop, kayit


def silinecekten_geri_al(ayarlar: Ayarlar, yol: str) -> dict:
    """_silinecek'e taşınmış dosyayı asıl yerine geri taşır. Asıl yerde aynı adlı dosya varsa
    EZİLMEZ (ada _1 eklenir). `yol`: _silinecek'teki şimdiki yer ya da dosyanın asıl yeri."""
    kaynak, asil, cop, kayit = _geri_alma_plani(ayarlar, yol)
    kaynak = guvenli_yol(kaynak, ayarlar)
    hedef = guvenli_yol(asil, ayarlar)  # config sonradan değiştiyse asıl yer artık izinli olmayabilir
    kok = _izinli_kok(hedef, ayarlar)
    if _silinecek_mi(hedef.relative_to(kok), ayarlar):
        raise ValueError(f"Asıl yer de bir _silinecek klasöründe görünüyor, geri alınmadı: {hedef}")
    gercek = _tasi(kaynak, hedef, ayarlar, "silinecekten_geri_al", kayitli=kayit is not None)
    with open(cop / SILINECEK_KAYIT, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"zaman": datetime.now().isoformat(timespec="seconds"), "islem": "geri_alindi",
                            "simdiki_yer": str(kaynak), "geri_yer": str(gercek)},
                           ensure_ascii=False) + "\n")
    sonuc = {"geri_alinan": str(kaynak), "yeni_yer": str(gercek)}
    notlar = []
    if not _ayni_yol(gercek, hedef):
        notlar.append(f"Asıl yerde aynı adlı dosya vardı, ezilmedi; {gercek.name} adıyla kondu.")
    if kayit is None:
        notlar.append("Kayıtta yoktu; _silinecek içindeki klasör yapısına göre geri kondu.")
    if notlar:
        sonuc["not"] = " ".join(notlar)
    return sonuc


def silinecekten_geri_al_onizleme(ayarlar: Ayarlar, argumanlar: dict) -> dict:
    kaynak, asil, _, kayit = _geri_alma_plani(ayarlar, argumanlar["yol"])
    hedef = guvenli_yol(asil, ayarlar)
    satirlar = [f"{kaynak}  →  {hedef}"]
    if os.path.lexists(hedef):
        satirlar.append(f"Orada aynı adlı dosya var: ezilmez, {_bos_ad(hedef).name} adıyla konur.")
    if kayit is None:
        satirlar.append("Kayıtta yok: klasör yapısına göre geri konacak.")
    elif kayit.get("zaman"):
        satirlar.append(f"Silinme isteği: {kayit['zaman']}" + (f" ({kayit['neden']})" if kayit.get("neden") else ""))
    return {"baslik": "Dosya _silinecek klasöründen asıl yerine geri taşınacak.", "satirlar": satirlar, "fazlasi": 0}


def dosya_tasi_onizleme(ayarlar: Ayarlar, argumanlar: dict) -> dict:
    k = guvenli_yol(argumanlar["kaynak"], ayarlar)
    h = guvenli_yol(argumanlar["hedef"], ayarlar)
    if h.is_dir():
        h = h / k.name
    satirlar = [f"{k}  →  {h}"]
    if os.path.lexists(h):
        satirlar.append(f"Hedefte aynı adlı dosya var: ezilmez, {_bos_ad(h).name} adıyla konur.")
    return {"baslik": "Taşınacak / yeniden adlandırılacak:", "satirlar": satirlar, "fazlasi": 0}


def dosya_sil_istegi_onizleme(ayarlar: Ayarlar, argumanlar: dict) -> dict:
    p = guvenli_yol(argumanlar["yol"], ayarlar)
    kok = _izinli_kok(p, ayarlar)
    hedef = kok / ayarlar.silinecek_klasor_adi / p.relative_to(kok)
    tur = "Klasör" if p.is_dir() else "Dosya"
    return {"baslik": f"{tur} SİLİNMEYECEK; _silinecek klasörüne taşınacak (geri alınabilir).",
            "satirlar": [f"{p}  →  {hedef}"], "fazlasi": 0}


def _kategori(p: Path) -> str:
    uz = p.suffix.lower()
    for ad, uzantilar in KATEGORILER.items():
        if uz in uzantilar:
            return ad
    return "Diger"


def _duzen_plani(ayarlar: Ayarlar, yol: str, yontem: str) -> tuple[Path, list[dict]]:
    kok = guvenli_yol(yol, ayarlar)
    _klasor_olmali(kok)
    plan = []
    for p, giris, _ in _gez(kok, ayarlar, derinlik=1):
        try:
            if not giris.is_file(follow_symlinks=False):
                continue
            st = giris.stat(follow_symlinks=False)
        except OSError:
            continue
        if p.name == SILINECEK_KAYIT:
            continue
        if yontem == "tarih":
            alt = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m")
        else:
            alt = _kategori(p)
        plan.append({"dosya": p.name, "kaynak": str(p), "hedef": str(kok / alt / p.name), "klasor": alt})
    return kok, plan


def _oneri_dizini(ayarlar: Ayarlar) -> Path:
    # Asistanın kendi veri klasörü: dosya araçları buraya erişemez, model öneriyi değiştiremez.
    return ayarlar.veri_dizini / "oneriler"


def _ayni_yol(a: Path | str, b: Path | str) -> bool:
    return os.path.normcase(str(a)) == os.path.normcase(str(b))


def _oneri_kaydet(ayarlar: Ayarlar, kok: Path, yontem: str, plan: list[dict]) -> str:
    d = _oneri_dizini(ayarlar)
    d.mkdir(parents=True, exist_ok=True)
    for _ in range(20):
        kimlik = secrets.token_hex(4)
        try:
            # "x": var olan öneri asla ezilmez.
            with open(d / f"{kimlik}.json", "x", encoding="utf-8", newline="\n") as f:
                json.dump({"kimlik": kimlik, "zaman": datetime.now().timestamp(), "klasor": str(kok),
                           "yontem": yontem, "plan": plan}, f, ensure_ascii=False)
            return kimlik
        except FileExistsError:
            continue
    raise RuntimeError("Öneri kimliği üretilemedi.")


def _oneri_yukle(ayarlar: Ayarlar, kok: Path, yontem: str | None, kimlik: str | None) -> dict:
    """Uygulanacak öneriyi bul: kimlik verildiyse o, yoksa bu klasör (+yöntem) için en yeni öneri."""
    d = _oneri_dizini(ayarlar)
    if kimlik:
        kimlik = str(kimlik).strip().lower()
        if not _ONERI_KIMLIK.match(kimlik) or not (d / f"{kimlik}.json").is_file():
            raise ValueError(f"'{kimlik}' kimlikli öneri yok. Önce klasor_duzen_onerisi çağır.")
        oneri = json.loads((d / f"{kimlik}.json").read_text(encoding="utf-8"))
        if not _ayni_yol(oneri["klasor"], kok):
            raise ValueError(f"Bu öneri başka bir klasör için: {oneri['klasor']}")
        if yontem and yontem != oneri["yontem"]:
            raise ValueError(f"Bu öneri '{oneri['yontem']}' yöntemiyle hazırlandı, '{yontem}' değil.")
    else:
        adaylar = []
        if d.is_dir():
            for f in d.glob("*.json"):
                try:
                    o = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if _ayni_yol(o.get("klasor", ""), kok) and (not yontem or o.get("yontem") == yontem):
                    adaylar.append(o)
        if not adaylar:
            raise ValueError(f"{kok} için öneri yok. Önce klasor_duzen_onerisi çağır ve kullanıcıya göster.")
        oneri = max(adaylar, key=lambda o: o["zaman"])
    if datetime.now().timestamp() - oneri["zaman"] > ONERI_GECERLILIK_SN:
        raise ValueError("Öneri 24 saatten eski. Yeni öneri al (klasor_duzen_onerisi) ve kullanıcıya göster.")
    if (d / f"{oneri['kimlik']}.uygulandi").exists():
        raise ValueError("Bu öneri zaten uygulandı. Yeni düzen için yeniden klasor_duzen_onerisi çağır.")
    return oneri


def _oneri_durumu(o: dict, kok: Path, ayarlar: Ayarlar) -> str | None:
    """Öneriden bu yana dosya değişti mi? None = taşınabilir, metin = atlanma nedeni."""
    k, h = Path(o["kaynak"]), Path(o["hedef"])
    if not _ayni_yol(k.parent, kok) or not _ayni_yol(h.parent.parent, kok):
        return "öneri kaydı geçersiz"
    try:
        guvenli_yol(k, ayarlar)
        guvenli_yol(h, ayarlar)
        st = os.stat(k, follow_symlinks=False)
    except FileNotFoundError:
        return "artık yok (taşınmış ya da silinmiş)"
    except (OSError, IzinHatasi) as e:
        return f"erişilemedi: {e}"
    if not stat.S_ISREG(st.st_mode):
        return "artık dosya değil"
    if st.st_size != o.get("boyut") or st.st_mtime_ns != o.get("degisim_ns"):
        return "öneriden sonra değişti"
    return None


def klasor_duzen_onerisi(ayarlar: Ayarlar, yol: str, yontem: str = "tur") -> dict:
    """SADECE öneri: klasördeki (alt klasörler hariç) dosyaları türe ya da aya göre gruplama planı. Hiçbir şey taşımaz.
    Plan `veri/oneriler/<kimlik>.json`'a kaydedilir; uygula SADECE bu listedeki dosyaları taşır."""
    kok, plan = _duzen_plani(ayarlar, yol, yontem)
    for o in plan:
        try:
            st = os.stat(o["kaynak"], follow_symlinks=False)
            o["boyut"], o["degisim_ns"] = st.st_size, st.st_mtime_ns
        except OSError:
            o["boyut"] = o["degisim_ns"] = None
    kimlik = _oneri_kaydet(ayarlar, kok, yontem, plan)
    ozet = Counter(o["klasor"] for o in plan)
    return {
        "klasor": str(kok),
        "yontem": yontem,
        "oneri_kimligi": kimlik,
        "tasinacak_dosya": len(plan),
        "ozet": dict(sorted(ozet.items())),
        "not": "Hiçbir şey taşınmadı. Kullanıcı onaylarsa klasor_duzenle_uygula bu oneri_kimligi ile çağrılır; "
               "sadece bu listedeki dosyalar taşınır.",
        # Modele kısa plan: dosya adı + gideceği alt klasör (tam yollar klasor + klasor/dosya'dan çıkar).
        "plan_gosterilen": min(len(plan), AZAMI_PLAN_GOSTER),
        "plan": [{"dosya": o["dosya"], "klasor": o["klasor"]} for o in plan[:AZAMI_PLAN_GOSTER]],
    }


def klasor_duzenle_uygula(ayarlar: Ayarlar, yol: str, yontem: str | None = None,
                          oneri_kimligi: str | None = None) -> dict:
    """Kayıtlı öneriyi uygular: SADECE öneride listelenen ve o zamandan beri değişmemiş dosyalar taşınır.
    Öneriden sonra gelen yeni dosyalara dokunulmaz. Ezme yok; her taşıma loglanır."""
    kok = guvenli_yol(yol, ayarlar)
    _klasor_olmali(kok)
    oneri = _oneri_yukle(ayarlar, kok, yontem, oneri_kimligi)
    # Uygulandı işareti ÖNCE ("x": iki kez aynı anda uygulanamaz).
    with open(_oneri_dizini(ayarlar) / f"{oneri['kimlik']}.uygulandi", "x", encoding="utf-8") as f:
        f.write(datetime.now().isoformat(timespec="seconds"))
    tasinan, hatalar, atlanan = [], [], []
    for o in oneri["plan"]:
        neden = _oneri_durumu(o, kok, ayarlar)
        if neden:
            atlanan.append({"dosya": o["dosya"], "neden": neden})
            continue
        try:
            hedef = guvenli_yol(o["hedef"], ayarlar)
            gercek = _tasi(Path(o["kaynak"]), hedef, ayarlar, "klasor_duzenle",
                           yontem=oneri["yontem"], oneri=oneri["kimlik"])
            tasinan.append({"dosya": o["dosya"], "hedef": str(gercek)})
        except Exception as e:  # bir dosyanın hatası diğerlerini durdurmasın
            hatalar.append({"dosya": o["dosya"], "hata": f"{type(e).__name__}: {e}"})
    onerideki = {os.path.normcase(o["kaynak"]) for o in oneri["plan"]}
    _, simdiki = _duzen_plani(ayarlar, str(kok), oneri["yontem"])
    yeni = [o["dosya"] for o in simdiki if os.path.normcase(o["kaynak"]) not in onerideki]
    sonuc = {"klasor": str(kok), "oneri_kimligi": oneri["kimlik"], "tasinan": len(tasinan),
             "hatali": len(hatalar), "atlanan": len(atlanan),
             "ozet": dict(sorted(Counter(Path(t["hedef"]).parent.name for t in tasinan).items())),
             "hatalar": hatalar[:20], "atlananlar": atlanan[:20],
             "ayrinti": [{"dosya": t["dosya"], "hedef": t["hedef"]} for t in tasinan[:AZAMI_PLAN_GOSTER]]}
    if yeni:
        sonuc["dokunulmayan_yeni_dosya"] = len(yeni)
        sonuc["not"] = (f"Öneriden sonra gelen {len(yeni)} dosyaya dokunulmadı "
                        f"(örn. {', '.join(yeni[:5])}). Onlar için yeni öneri gerekir.")
    return sonuc


def klasor_duzenle_onizleme(ayarlar: Ayarlar, argumanlar: dict) -> dict:
    """Onay kutusu için: bu çağrı onaylanırsa hangi dosyalar nereye taşınacak (hiçbir şeye dokunmaz)."""
    kok = guvenli_yol(argumanlar["yol"], ayarlar)
    oneri = _oneri_yukle(ayarlar, kok, argumanlar.get("yontem"), argumanlar.get("oneri_kimligi"))
    satirlar, atlanacak = [], 0
    for o in oneri["plan"]:
        neden = _oneri_durumu(o, kok, ayarlar)
        if neden:
            atlanacak += 1
            satirlar.append(f"{o['dosya']}  (atlanacak: {neden})")
        else:
            satirlar.append(f"{o['dosya']}  →  {o['klasor']}{os.sep}")
    tasinacak = len(oneri["plan"]) - atlanacak
    baslik = f"{kok} içinde {tasinacak} dosya taşınacak"
    if atlanacak:
        baslik += f", {atlanacak} dosya atlanacak"
    return {"baslik": baslik + ". Listede olmayan dosyalara dokunulmaz.",
            "satirlar": satirlar[:ONAY_ONIZLEME_SATIR],
            "fazlasi": max(0, len(satirlar) - ONAY_ONIZLEME_SATIR)}


# ---------------------------------------------------------------- kayıt


def _sema(ozellikler: dict, zorunlu: list[str]) -> dict:
    return {"type": "object", "properties": ozellikler, "required": zorunlu}


_YOL = {"type": "string"}  # "tam yol" kuralı ve örneği sistem mesajında (bağlam tasarrufu)


def dosya_araclari() -> list[Arac]:
    return [
        Arac("dosya_listele", "Klasörün içindekileri listeler.", dosya_listele,
             _sema({"yol": _YOL}, ["yol"])),
        Arac("dosya_ara",
             "Dosya arar (alt klasörler dahil): ad (parça ya da *.pdf), uzanti ('pdf,docx') ya da icerik (metin içinde).",
             dosya_ara,
             _sema({"klasor": _YOL, "ad": {"type": "string"}, "uzanti": {"type": "string"},
                    "icerik": {"type": "string"}},
                   ["klasor"])),
        Arac("dosya_oku", "Dosya metnini okur (txt, md, csv, pdf, docx, xlsx). Devamı için baslangic.",
             dosya_oku,
             _sema({"yol": _YOL, "baslangic": {"type": "integer"}}, ["yol"])),
        Arac("dosya_tasi",
             "Taşır ya da yeniden adlandırır. Hedef klasörse içine taşır. Ezmez (_1 ekler).",
             dosya_tasi,
             _sema({"kaynak": {"type": "string"}, "hedef": {"type": "string"}}, ["kaynak", "hedef"]),
             degistirir=True, onizleme=dosya_tasi_onizleme),
        Arac("dosya_sil_istegi",
             "Silme isteği: dosya SİLİNMEZ, _silinecek klasörüne taşınır.",
             dosya_sil_istegi,
             _sema({"yol": {"type": "string"}, "neden": {"type": "string"}}, ["yol"]),
             degistirir=True, onizleme=dosya_sil_istegi_onizleme),
        Arac("silinecekten_geri_al",
             "_silinecek'e taşınan dosyayı asıl yerine geri taşır. yol: şimdiki ya da asıl yeri.",
             silinecekten_geri_al, _sema({"yol": _YOL}, ["yol"]),
             degistirir=True, onizleme=silinecekten_geri_al_onizleme),
        Arac("klasor_duzen_onerisi",
             "Klasörü türe ya da aya göre düzenleme ÖNERİSİ. Hiçbir şey taşımaz.",
             klasor_duzen_onerisi,
             _sema({"yol": _YOL, "yontem": {"type": "string", "enum": ["tur", "tarih"]}}, ["yol"])),
        Arac("klasor_duzenle_uygula",
             "Öneriyi uygular (sadece öneride listelenen dosyalar). SADECE kullanıcı öneriyi görüp onaylayınca.",
             klasor_duzenle_uygula,
             _sema({"yol": _YOL, "yontem": {"type": "string", "enum": ["tur", "tarih"]},
                    "oneri_kimligi": {"type": "string"}}, ["yol"]),
             degistirir=True, onizleme=klasor_duzenle_onizleme),
    ]
