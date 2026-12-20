"""Notlar ve günlük: not_ekle, notlari_ara, not_guncelle, not_arsivle, gunluk_ozet, haftalik_ozet,
notlari_disa_aktar.

Depolama: kok_dizin/veri/notlar.db (SQLite, Python ile birlikte gelir, ek kurulum yok).
Notlar asistanın kendi klasöründe durur; dosya araçları bu klasöre zaten erişemez.

Güvenlik (değiştirilemez):
- NOT SİLME YOK. `not_arsivle` notu sadece gizler, geri alınabilir.
- `not_guncelle` değiştirmeden önce eski hâli `not_gecmisi` tablosuna yedekler.
- Markdown dışa aktarımı izinli klasöre (guvenli_yol) ya da kok_dizin/veri/disa_aktarim'a yazar;
  dosya varsa önce yedeklenir.
- Her değişiklik işlem loguna yazılır.

Özetleme: araçlar notları ve sayıları döndürür; özet metnini model yazar.
Linux'ta pytest ile test edildi; Windows PC'de ve gerçek modelle test EDİLMEDİ.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from ..config import Ayarlar
from ..guvenlik import guvenli_yol, yedekle
from ..islem_log import islem_kaydet, islemleri_oku
from .dosya import sadelestir
from .kayit import Arac

AZAMI_NOT_METNI = 20000
AZAMI_BASLIK = 200
OZET_KARAKTER_SINIRI = 12000  # gunluk/haftalik ozet modele en fazla bu kadar not metni gönderir
TURLER = ("not", "gunluk")
GUNLER = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
AYLAR = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
         "Eylül", "Ekim", "Kasım", "Aralık")

_SEMA = """
CREATE TABLE IF NOT EXISTS notlar (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    olusturma TEXT NOT NULL,
    guncelleme TEXT,
    tarih TEXT NOT NULL,
    tur TEXT NOT NULL,
    baslik TEXT NOT NULL DEFAULT '',
    metin TEXT NOT NULL,
    etiketler TEXT NOT NULL DEFAULT '',
    arama TEXT NOT NULL,
    arsiv INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_notlar_tarih ON notlar(tarih);
CREATE TABLE IF NOT EXISTS not_gecmisi (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    not_id INTEGER NOT NULL,
    zaman TEXT NOT NULL,
    baslik TEXT NOT NULL,
    metin TEXT NOT NULL,
    etiketler TEXT NOT NULL
);
"""

_ETIKET_DESENI = re.compile(r"(?<![\w#])#(\w[\w\-]*)", re.UNICODE)


def _simdi() -> datetime:
    """Testlerde monkeypatch ile değiştirilir."""
    return datetime.now()


# ---------------------------------------------------------------- yardımcılar


def db_yolu(ayarlar: Ayarlar) -> Path:
    return ayarlar.veri_dizini / "notlar.db"


def _baglan(ayarlar: Ayarlar) -> sqlite3.Connection:
    yol = db_yolu(ayarlar)
    yol.parent.mkdir(parents=True, exist_ok=True)
    bag = sqlite3.connect(str(yol), timeout=10)
    bag.row_factory = sqlite3.Row
    bag.executescript(_SEMA)
    return bag


def tarih_coz(metin: str | None, bugun: date | None = None) -> date:
    """'bugün', 'dün', 'yarın', '2026-12-09', '09.12.2026', '9/12/2026' -> date."""
    bugun = bugun or _simdi().date()
    s = (metin or "").strip().lower()
    if s in ("", "bugün", "bugun", "today"):
        return bugun
    if s in ("dün", "dun", "yesterday"):
        return bugun - timedelta(days=1)
    if s in ("yarın", "yarin"):
        return bugun + timedelta(days=1)
    for bicim in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, bicim).date()
        except ValueError:
            continue
    raise ValueError(f"Tarih anlaşılmadı: '{metin}'. Örnek: 'bugün', 'dün', '2026-12-09' ya da '09.12.2026'.")


def tr_kucuk(metin: str) -> str:
    """Türkçe küçük harf: 'İŞ' -> 'iş', 'IRMAK' -> 'ırmak'. (str.lower() 'İ'yi 'i̇' yapar.)"""
    return metin.replace("İ", "i").replace("I", "ı").lower()


def _etiket_listesi(etiketler, metin: str = "") -> list[str]:
    """Etiketleri ('a, b' ya da ['a','b']) ve metindeki #etiketleri birleştirir; sırayı korur, tekrarı atar."""
    if isinstance(etiketler, str):
        ham = re.split(r"[,;]", etiketler)
    else:
        ham = list(etiketler or [])
    ham += _ETIKET_DESENI.findall(metin or "")
    sonuc: list[str] = []
    gorulen: set[str] = set()
    for e in ham:
        e = tr_kucuk(str(e).strip().lstrip("#").strip())
        e = re.sub(r"\s+", "-", e)
        if e and sadelestir(e) not in gorulen:
            gorulen.add(sadelestir(e))
            sonuc.append(e[:50])
    return sonuc[:20]


def _arama_metni(baslik: str, metin: str, etiketler: list[str]) -> str:
    return sadelestir(" ".join([baslik, metin, " ".join(etiketler)]))


def _satir(r: sqlite3.Row, kisalt: int | None = None) -> dict:
    metin = r["metin"]
    d = {
        "id": r["id"],
        "tarih": r["tarih"],
        "tur": r["tur"],
        "baslik": r["baslik"],
        "metin": metin,
        "etiketler": [e for e in r["etiketler"].split(",") if e],
        "olusturma": r["olusturma"],
    }
    if r["guncelleme"]:
        d["guncelleme"] = r["guncelleme"]
    if r["arsiv"]:
        d["arsiv"] = True
    if kisalt and len(metin) > kisalt:
        d["metin"] = metin[:kisalt] + "…"
        d["kisaltildi"] = True
    return d


def _metin_dogrula(metin: str) -> str:
    metin = (metin or "").strip()
    if not metin:
        raise ValueError("Not metni boş olamaz.")
    if len(metin) > AZAMI_NOT_METNI:
        raise ValueError(f"Not çok uzun ({len(metin)} karakter). En fazla {AZAMI_NOT_METNI} karakter.")
    return metin


def _not_getir(bag: sqlite3.Connection, not_id: int) -> sqlite3.Row:
    r = bag.execute("SELECT * FROM notlar WHERE id = ?", (not_id,)).fetchone()
    if r is None:
        raise ValueError(f"{not_id} numaralı not yok. Önce notlari_ara ile doğru numarayı bul.")
    return r


def _like(kelime: str) -> str:
    return "%" + kelime.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _gun_adi(t: date) -> str:
    return GUNLER[t.weekday()]


def _uzun_tarih(t: date) -> str:
    return f"{t.day} {AYLAR[t.month - 1]} {t.year} {_gun_adi(t)}"


# ---------------------------------------------------------------- yazma araçları


def not_ekle(ayarlar: Ayarlar, metin: str, baslik: str = "", etiketler=None,
             tur: str = "not", tarih: str = "") -> dict:
    metin = _metin_dogrula(metin)
    baslik = (baslik or "").strip()[:AZAMI_BASLIK]
    if tur not in TURLER:
        raise ValueError(f"tur şunlardan biri olmalı: {list(TURLER)}")
    simdi = _simdi()
    gun = tarih_coz(tarih, simdi.date())
    etiket = _etiket_listesi(etiketler, metin)
    with closing(_baglan(ayarlar)) as bag, bag:
        imlec = bag.execute(
            "INSERT INTO notlar (olusturma, tarih, tur, baslik, metin, etiketler, arama) VALUES (?,?,?,?,?,?,?)",
            (simdi.isoformat(timespec="seconds"), gun.isoformat(), tur, baslik, metin,
             ",".join(etiket), _arama_metni(baslik, metin, etiket)),
        )
        not_id = imlec.lastrowid
    islem_kaydet(ayarlar, "not_ekle", not_id=not_id, tur=tur, tarih=gun.isoformat(), karakter=len(metin))
    return {"id": not_id, "tarih": gun.isoformat(), "tur": tur, "baslik": baslik, "etiketler": etiket,
            "mesaj": f"{'Günlük' if tur == 'gunluk' else 'Not'} kaydedildi (no {not_id})."}


def not_guncelle(ayarlar: Ayarlar, id: int, metin: str | None = None, baslik: str | None = None,
                 etiketler=None, ekle: bool = False) -> dict:
    """Notu değiştirir. Eski hâli önce not_gecmisi'ne yedeklenir. ekle=True ise metin sona eklenir."""
    if metin is None and baslik is None and etiketler is None:
        raise ValueError("Değiştirilecek bir şey yok: metin, baslik ya da etiketler ver.")
    with closing(_baglan(ayarlar)) as bag, bag:
        eski = _not_getir(bag, id)
        yeni_metin = eski["metin"]
        if metin is not None:
            yeni_metin = _metin_dogrula(eski["metin"] + "\n" + metin.strip() if ekle else metin)
        yeni_baslik = eski["baslik"] if baslik is None else baslik.strip()[:AZAMI_BASLIK]
        if etiketler is None:
            etiket = _etiket_listesi(eski["etiketler"], yeni_metin)
        else:
            etiket = _etiket_listesi(etiketler, yeni_metin)
        simdi = _simdi().isoformat(timespec="seconds")
        bag.execute(
            "INSERT INTO not_gecmisi (not_id, zaman, baslik, metin, etiketler) VALUES (?,?,?,?,?)",
            (id, simdi, eski["baslik"], eski["metin"], eski["etiketler"]),
        )
        bag.execute(
            "UPDATE notlar SET baslik=?, metin=?, etiketler=?, arama=?, guncelleme=? WHERE id=?",
            (yeni_baslik, yeni_metin, ",".join(etiket), _arama_metni(yeni_baslik, yeni_metin, etiket), simdi, id),
        )
        guncel = _not_getir(bag, id)
    islem_kaydet(ayarlar, "not_guncelle", not_id=id, ekle=ekle)
    return {"not": _satir(guncel), "mesaj": f"Not {id} güncellendi; eski hâli yedeklendi."}


def not_arsivle(ayarlar: Ayarlar, id: int, geri_al: bool = False) -> dict:
    """Notu SİLMEZ: arşive alır (aramada görünmez). geri_al=True arşivden çıkarır."""
    with closing(_baglan(ayarlar)) as bag, bag:
        _not_getir(bag, id)
        bag.execute("UPDATE notlar SET arsiv=? WHERE id=?", (0 if geri_al else 1, id))
    islem_kaydet(ayarlar, "not_arsivle", not_id=id, geri_al=geri_al)
    return {"id": id, "arsiv": not geri_al,
            "mesaj": f"Not {id} arşivden çıkarıldı." if geri_al else f"Not {id} arşive alındı (silinmedi)."}


# ---------------------------------------------------------------- okuma araçları


def notlari_ara(ayarlar: Ayarlar, sorgu: str = "", etiket: str = "", tur: str = "",
                baslangic: str = "", bitis: str = "", azami: int = 20, arsiv_dahil: bool = False) -> dict:
    """Kelimelerin hepsini içeren notlar (Türkçe karakter/büyük harf duyarsız), yeniden eskiye."""
    kosullar, deger = [], []
    for kelime in sadelestir(sorgu or "").split():
        kosullar.append("arama LIKE ? ESCAPE '\\'")
        deger.append(_like(kelime))
    if tur:
        if tur not in TURLER:
            raise ValueError(f"tur şunlardan biri olmalı: {list(TURLER)}")
        kosullar.append("tur = ?")
        deger.append(tur)
    if baslangic:
        kosullar.append("tarih >= ?")
        deger.append(tarih_coz(baslangic).isoformat())
    if bitis:
        kosullar.append("tarih <= ?")
        deger.append(tarih_coz(bitis).isoformat())
    if not arsiv_dahil:
        kosullar.append("arsiv = 0")
    sql = "SELECT * FROM notlar" + (" WHERE " + " AND ".join(kosullar) if kosullar else "")
    sql += " ORDER BY tarih DESC, id DESC"
    azami = max(1, min(int(azami), 100))
    with closing(_baglan(ayarlar)) as bag:
        satirlar = bag.execute(sql, deger).fetchall()
    if etiket:
        # Etiketler okunur hâliyle saklanır; Türkçe karakter duyarsız eşleme Python tarafında.
        hedef = sadelestir(etiket.strip().lstrip("#"))
        satirlar = [r for r in satirlar if hedef in {sadelestir(x) for x in r["etiketler"].split(",") if x}]
    return {
        "bulunan": len(satirlar),
        "gosterilen": min(len(satirlar), azami),
        "notlar": [_satir(r, kisalt=500) for r in satirlar[:azami]],
    }


def _notlar_aralik(ayarlar: Ayarlar, bas: date, bit: date) -> list[sqlite3.Row]:
    with closing(_baglan(ayarlar)) as bag:
        return bag.execute(
            "SELECT * FROM notlar WHERE arsiv = 0 AND tarih >= ? AND tarih <= ? ORDER BY tarih, id",
            (bas.isoformat(), bit.isoformat()),
        ).fetchall()


def _sinirli(satirlar: list[sqlite3.Row], sinir: int = OZET_KARAKTER_SINIRI) -> tuple[list[dict], bool]:
    """Notları modele gönderilecek toplam karakter sınırıyla döndürür."""
    sonuc, toplam, kesildi = [], 0, False
    for r in satirlar:
        d = _satir(r)
        kalan = sinir - toplam
        if kalan <= 0:
            kesildi = True
            break
        if len(d["metin"]) > kalan:
            d["metin"] = d["metin"][:kalan] + "…"
            d["kisaltildi"] = True
            kesildi = True
        toplam += len(d["metin"])
        sonuc.append(d)
    return sonuc, kesildi


def _islem_sayilari(ayarlar: Ayarlar, bas: date, bit: date) -> dict:
    """O günlerde asistanın yaptığı dosya/not işlemlerinin sayısı (arac:* çağrı kayıtları hariç)."""
    sayac: Counter = Counter()
    for k in islemleri_oku(ayarlar):
        zaman = str(k.get("zaman", ""))[:10]
        islem = str(k.get("islem", ""))
        if bas.isoformat() <= zaman <= bit.isoformat() and not islem.startswith("arac:") and k.get("basarili", True):
            sayac[islem] += 1
    return dict(sayac.most_common())


def gunluk_ozet(ayarlar: Ayarlar, tarih: str = "bugün") -> dict:
    gun = tarih_coz(tarih)
    satirlar = _notlar_aralik(ayarlar, gun, gun)
    notlar, kesildi = _sinirli(satirlar)
    etiketler = Counter(e for r in satirlar for e in r["etiketler"].split(",") if e)
    sonuc = {
        "tarih": gun.isoformat(),
        "gun": _uzun_tarih(gun),
        "not_sayisi": sum(1 for r in satirlar if r["tur"] == "not"),
        "gunluk_sayisi": sum(1 for r in satirlar if r["tur"] == "gunluk"),
        "etiketler": dict(etiketler.most_common(10)),
        "asistan_islemleri": _islem_sayilari(ayarlar, gun, gun),
        "notlar": notlar,
        "talimat": "Bu notları kullanıcıya kısa ve maddeli Türkçe özetle. Not yoksa bunu açıkça söyle, uydurma.",
    }
    if kesildi:
        sonuc["uyari"] = "Notlar uzun olduğu için bir kısmı kısaltıldı; ayrıntı için notlari_ara kullan."
    return sonuc


def haftalik_ozet(ayarlar: Ayarlar, tarih: str = "bugün") -> dict:
    """tarih'i içeren haftanın (Pazartesi-Pazar) notları, güne göre."""
    gun = tarih_coz(tarih)
    bas = gun - timedelta(days=gun.weekday())
    bit = bas + timedelta(days=6)
    satirlar = _notlar_aralik(ayarlar, bas, bit)
    notlar, kesildi = _sinirli(satirlar)
    gunler = []
    for i in range(7):
        t = bas + timedelta(days=i)
        o_gun = [n for n in notlar if n["tarih"] == t.isoformat()]
        gunler.append({"tarih": t.isoformat(), "gun": _gun_adi(t), "not_sayisi": len(o_gun), "notlar": o_gun})
    etiketler = Counter(e for r in satirlar for e in r["etiketler"].split(",") if e)
    sonuc = {
        "hafta": f"{_uzun_tarih(bas)} – {_uzun_tarih(bit)}",
        "baslangic": bas.isoformat(),
        "bitis": bit.isoformat(),
        "toplam_not": len(satirlar),
        "etiketler": dict(etiketler.most_common(10)),
        "asistan_islemleri": _islem_sayilari(ayarlar, bas, bit),
        "gunler": gunler,
        "talimat": "Haftayı kısa Türkçe özetle: öne çıkan işler, tekrar eden konular, yarım kalanlar. Uydurma.",
    }
    if kesildi:
        sonuc["uyari"] = "Notlar uzun olduğu için bir kısmı kısaltıldı; ayrıntı için notlari_ara kullan."
    return sonuc


def _markdown(satirlar: list[sqlite3.Row], bas: date, bit: date) -> str:
    satir = [f"# Notlar: {_uzun_tarih(bas)} – {_uzun_tarih(bit)}", ""]
    onceki = None
    for r in satirlar:
        t = date.fromisoformat(r["tarih"])
        if t != onceki:
            satir += [f"## {_uzun_tarih(t)}", ""]
            onceki = t
        saat = r["olusturma"][11:16]
        tur = "Günlük" if r["tur"] == "gunluk" else "Not"
        baslik = f" — {r['baslik']}" if r["baslik"] else ""
        satir.append(f"### {saat} · {tur} {r['id']}{baslik}")
        satir.append("")
        satir.append(r["metin"])
        if r["etiketler"]:
            satir.append("")
            satir.append("Etiketler: " + " ".join("#" + e for e in r["etiketler"].split(",") if e))
        satir.append("")
    if not satirlar:
        satir.append("_Bu aralıkta not yok._")
    return "\n".join(satir) + "\n"


def _disa_aktar_plani(ayarlar: Ayarlar, baslangic: str, bitis: str, hedef_klasor: str):
    """Tarih aralığı ve yazılacak dosya (hiçbir şeye dokunmaz; önizleme de kullanır)."""
    bugun = _simdi().date()
    bas = tarih_coz(baslangic) if baslangic else bugun.replace(day=1)
    bit = tarih_coz(bitis) if bitis else bugun
    if bas > bit:
        raise ValueError("baslangic, bitis'ten sonra olamaz.")
    if hedef_klasor:
        klasor = guvenli_yol(hedef_klasor, ayarlar)
        if klasor.exists() and not klasor.is_dir():
            raise NotADirectoryError(f"Bu bir klasör değil: {klasor}")
    else:
        klasor = ayarlar.veri_dizini / "disa_aktarim"
    return bas, bit, klasor, klasor / f"notlar_{bas.isoformat()}_{bit.isoformat()}.md"


def notlari_disa_aktar_onizleme(ayarlar: Ayarlar, argumanlar: dict) -> dict:
    """Onay kutusu için: hangi dosya yazılacak, kaç not, var olan dosyanın yedeği alınacak mı."""
    bas, bit, _, dosya = _disa_aktar_plani(
        ayarlar, argumanlar.get("baslangic", ""), argumanlar.get("bitis", ""), argumanlar.get("hedef_klasor", ""))
    # Veritabanı yoksa oluşturmamak için önce bakılır (önizleme hiçbir şey yaratmaz).
    adet = len(_notlar_aralik(ayarlar, bas, bit)) if db_yolu(ayarlar).is_file() else 0
    if dosya.exists():
        baslik = f"{dosya.name} zaten var: eski hâli yedeklenip ({ayarlar.yedek_dizini}) üzerine yazılacak."
    else:
        baslik = f"Yeni dosya oluşturulacak: {dosya}"
    return {"baslik": baslik, "fazlasi": 0,
            "satirlar": [f"Kaydedilecek yer: {dosya}",
                         f"Tarih aralığı: {bas.strftime('%d.%m.%Y')} – {bit.strftime('%d.%m.%Y')}",
                         f"{adet} not yazılacak (arşivdekiler hariç)"]}


def notlari_disa_aktar(ayarlar: Ayarlar, baslangic: str = "", bitis: str = "", hedef_klasor: str = "") -> dict:
    """Tarih aralığındaki notları tek bir Markdown (.md) dosyasına yazar. Varsayılan: bu ay."""
    bas, bit, klasor, dosya = _disa_aktar_plani(ayarlar, baslangic, bitis, hedef_klasor)
    klasor.mkdir(parents=True, exist_ok=True)
    yedek = yedekle(dosya, ayarlar)  # üzerine yazmadan önce yedek
    satirlar = _notlar_aralik(ayarlar, bas, bit)
    # utf-8-sig: eski Windows Not Defteri de Türkçe karakterleri doğru göstersin.
    dosya.write_text(_markdown(satirlar, bas, bit), encoding="utf-8-sig")
    islem_kaydet(ayarlar, "notlari_disa_aktar", dosya=dosya, not_sayisi=len(satirlar),
                 yedek=str(yedek) if yedek else None)
    sonuc = {"dosya": str(dosya), "not_sayisi": len(satirlar), "baslangic": bas.isoformat(), "bitis": bit.isoformat()}
    if yedek:
        sonuc["yedek"] = str(yedek)
    return sonuc


# ---------------------------------------------------------------- kayıt


def _sema(ozellikler: dict, zorunlu: list[str]) -> dict:
    return {"type": "object", "properties": ozellikler, "required": zorunlu}


# Tarih yazımı ('bugün', 'dün', 2026-12-09, 09.12.2026) sistem mesajında bir kez anlatılır (bağlam tasarrufu).
_TARIH = {"type": "string"}
_ETIKETLER = {"type": "string", "description": "virgülle"}


def not_araclari() -> list[Arac]:
    return [
        Arac("not_ekle",
             "Not ya da günlük kaydı ekler ('not al', 'günlüğüme yaz'). #etiket otomatik etiket olur.",
             not_ekle,
             _sema({"metin": {"type": "string"}, "baslik": {"type": "string"}, "etiketler": _ETIKETLER,
                    "tur": {"type": "string", "enum": list(TURLER)}, "tarih": _TARIH}, ["metin"]),
             degistirir=True),
        Arac("notlari_ara",
             "Notlarda arar (kelime, etiket, tür, tarih aralığı). Boş sorgu: son notlar.",
             notlari_ara,
             _sema({"sorgu": {"type": "string"}, "etiket": {"type": "string"},
                    "tur": {"type": "string", "enum": list(TURLER)},
                    "baslangic": _TARIH, "bitis": _TARIH,
                    "arsiv_dahil": {"type": "boolean"}}, [])),
        Arac("not_guncelle",
             "Notu id ile değiştirir; ekle=true metni sona ekler. Eskisi yedeklenir.",
             not_guncelle,
             _sema({"id": {"type": "integer"}, "metin": {"type": "string"}, "baslik": {"type": "string"},
                    "etiketler": _ETIKETLER, "ekle": {"type": "boolean"}}, ["id"]),
             degistirir=True),
        Arac("not_arsivle",
             "Not silme isteği: SİLİNMEZ, arşivlenir. geri_al=true geri getirir.",
             not_arsivle,
             _sema({"id": {"type": "integer"}, "geri_al": {"type": "boolean"}}, ["id"]),
             degistirir=True),
        Arac("gunluk_ozet", "Bir günün notları ve işlemleri; sonra özetle.",
             gunluk_ozet, _sema({"tarih": _TARIH}, [])),
        Arac("haftalik_ozet", "Tarihi içeren haftanın (Pzt-Paz) notları; sonra özetle.",
             haftalik_ozet, _sema({"tarih": _TARIH}, [])),
        Arac("notlari_disa_aktar",
             "Notları .md dosyasına yazar (varsayılan: bu ay).",
             notlari_disa_aktar,
             _sema({"baslangic": _TARIH, "bitis": _TARIH,
                    "hedef_klasor": {"type": "string"}}, []),
             degistirir=True, onizleme=notlari_disa_aktar_onizleme),
    ]
