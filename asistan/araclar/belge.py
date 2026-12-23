"""Uzun belge özeti (belge_ozetle): PDF / DOCX / TXT / MD / XLSX ...

Neden: dosya_oku bir seferde 4000 karakter verir; 30 sayfalık bir PDF ~10 okuma ister, ajan adım
sınırı (8) ve 8192 token bağlam buna yetmez. Burada:
  1) metin ~3000 karakterlik parçalara bölünür (paragraf/satır sınırında, sayfa numaraları korunur),
  2) her parça modele AYRI, kısa, araç tanımı OLMAYAN bir çağrıyla özetletilir,
  3) parça özetleri gerekirse kademeli birleştirilir (her birleştirme çağrısı ~6000 karakteri aşmaz),
  4) tek bir son özet yazılır. Ajanın bağlamına sadece son özet girer.

Dosyaya dokunmaz (sadece okur), onay gerektirmez. Her model çağrısı işlem loguna ölçümüyle yazılır.
Sahte (mock) LLM ile test edildi; gerçek modelle (Ollama, 7-8B) PC'de test EDİLMEDİ.
Süre tahmini (ÖLÇÜLMEDİ): parça başına birkaç saniye; 30 sayfa (~13 parça + birleştirme) 1-2 dakika.
"""

from __future__ import annotations

import re
import time
from typing import Any, Callable

from ..config import Ayarlar
from ..llm.base import LLM
from ..llm.olcum import olculu_cagir
from .dosya import metin_cikar, okunacak_dosya
from .kayit import Arac

PARCA_KARAKTER = 3000
# Tek seferde en fazla bu kadar karakter özetlenir (~50 parça). Fazlası "devami_var" ile bildirilir.
AZAMI_BELGE_KARAKTER = 150_000
# Bir birleştirme çağrısına giden özetlerin toplam karakteri (8192 token bağlama rahat sığsın; tahmin).
BIRLESTIRME_SINIRI = 6000
# Model bir parça için çok uzun yazarsa birleştirmeye en fazla bu kadarı girer (ilerleme garantisi).
AZAMI_PARCA_OZETI = 1500
AZAMI_KADEME = 6

MADDE = {"kisa": (3, 5), "orta": (5, 10), "uzun": (8, 15)}  # (parça başına, son özette)

_SAYFA = re.compile(r"^--- Sayfa (\d+) ---$")

PARCA_SISTEM = (
    "Sen bir özetleme yardımcısısın. Sana bir belgenin BİR PARÇASI verilecek. Bu parçayı Türkçe, "
    "en fazla {madde} kısa madde hâlinde özetle. Sayıları, tarihleri, tutarları ve özel adları AYNEN koru. "
    "Metinde olmayan hiçbir şey ekleme, yorum yapma. Sadece maddeleri yaz."
)
ARA_SISTEM = (
    "Sana bir belgenin ardışık bölümlerinin özetleri verilecek. Bunları Türkçe, en fazla {madde} madde "
    "hâlinde tek bir ara özette birleştir. Sayıları, tarihleri ve adları aynen koru; tekrarları birleştir; "
    "özetlerde olmayan bir şey ekleme. Sadece maddeleri yaz."
)
SON_SISTEM = (
    "Sana bir belgenin bölüm bölüm çıkarılmış özetleri verilecek. Bunlardan tek, tutarlı bir Türkçe özet yaz: "
    "önce 1-2 cümlelik genel bakış, sonra en önemli noktalar madde madde (en fazla {madde} madde). "
    "Sayıları ve tarihleri aynen koru, tekrarları birleştir, özetlerde olmayan bir şey ekleme."
)
TEK_SISTEM = (
    "Sana kısa bir belgenin tamamı verilecek. Türkçe özetle: önce 1-2 cümlelik genel bakış, sonra en önemli "
    "noktalar madde madde (en fazla {madde} madde). Sayıları, tarihleri ve adları aynen koru; metinde olmayan "
    "bir şey ekleme."
)


def _bol(satir: str, boyut: int) -> list[str]:
    """Tek bir uzun satırı boşluk sınırında `boyut`luk parçalara böler."""
    parcalar = []
    while len(satir) > boyut:
        kes = satir.rfind(" ", boyut // 2, boyut)
        if kes <= 0:
            kes = boyut
        parcalar.append(satir[:kes].rstrip())
        satir = satir[kes:].lstrip()
    if satir:
        parcalar.append(satir)
    return parcalar


def parcala(metin: str, boyut: int = PARCA_KARAKTER) -> list[dict]:
    """Metni ~`boyut` karakterlik parçalara böler. Her parça: {"metin", "sayfa": "3" | "3-4" | None}.
    Satırlar bölünmez (`boyut`tan uzun tek satır hariç). PDF'teki '--- Sayfa N ---' işaretlerinden
    parçanın sayfa aralığı çıkarılır. İçeriksiz (sadece işaret/boşluk) parça üretilmez."""
    parcalar: list[dict] = []
    satirlar: list[str] = []
    uzunluk = 0
    sayfa: int | None = None
    ilk: int | None = None  # parçadaki ilk/son İÇERİK satırının sayfası
    son: int | None = None
    icerikli = False

    def kapat() -> None:
        nonlocal satirlar, uzunluk, ilk, son, icerikli
        if icerikli:
            aralik = None if ilk is None else (str(ilk) if son == ilk else f"{ilk}-{son}")
            parcalar.append({"metin": "\n".join(satirlar).strip(), "sayfa": aralik})
            satirlar, uzunluk = [], 0
        else:
            # İçeriksiz kuyruk (örn. tek başına '--- Sayfa N ---'): sonraki parçaya devret.
            satirlar = [x for x in satirlar if x.strip()]
            uzunluk = sum(len(x) + 1 for x in satirlar)
        ilk = son = None
        icerikli = False

    for ham in metin.splitlines():
        isaret = _SAYFA.match(ham.strip())
        if isaret:
            sayfa = int(isaret.group(1))
        for s in (_bol(ham, boyut) if ham else [""]):
            if uzunluk + len(s) + 1 > boyut and icerikli:
                kapat()
            satirlar.append(s)
            uzunluk += len(s) + 1
            if s.strip() and not isaret:
                if ilk is None:
                    ilk = sayfa
                son = sayfa
                icerikli = True
    kapat()
    return parcalar


def _etiket(i: int, n: int, sayfa: str | None) -> str:
    return f"Bölüm {i}/{n}" + (f" (sayfa {sayfa})" if sayfa else "")


def _sistem(sablon: str, madde: int, odak: str) -> str:
    s = sablon.format(madde=madde)
    if odak:
        s += f"\nKullanıcı özellikle şuna odaklanmanı istiyor: {odak}. Bununla ilgili bilgileri öne çıkar."
    return s


class _Ozetleyici:
    def __init__(self, llm: LLM, ayarlar: Ayarlar, ad: str, odak: str):
        self.llm, self.ayarlar, self.ad, self.odak = llm, ayarlar, ad, odak
        self.cagri = 0

    def sor(self, sistem: str, kullanici: str) -> str:
        self.cagri += 1
        yanit = olculu_cagir(
            self.llm, self.ayarlar,
            [{"role": "system", "content": sistem}, {"role": "user", "content": kullanici}],
            None, "belge_ozetle",
        )
        return (yanit.icerik or "").strip() or "(Bu bölüm için özet çıkmadı.)"


def _gruplar(ozetler: list[str], sinir: int) -> list[list[str]]:
    gruplar: list[list[str]] = [[]]
    boy = 0
    for o in ozetler:
        if gruplar[-1] and boy + len(o) > sinir:
            gruplar.append([])
            boy = 0
        gruplar[-1].append(o)
        boy += len(o) + 2
    return gruplar


def belge_ozetle(
    ayarlar: Ayarlar,
    llm: LLM,
    yol: str,
    odak: str = "",
    uzunluk: str = "orta",
    baslangic: int = 0,
    ilerleme: Callable[[str], None] | None = None,
) -> dict:
    """ilerleme: ajan verir (model veremez), arayüzde "Bölüm 3/12 özetleniyor" göstermek için."""
    baslama_zamani = time.monotonic()

    def bildir(metin: str) -> None:
        if ilerleme is not None:
            try:
                ilerleme(metin)
            except Exception:  # gösterim hatası özeti bozmasın
                pass

    p = okunacak_dosya(ayarlar, yol)
    baslangic = max(0, baslangic)
    metin, ek = metin_cikar(p, gereken=baslangic + AZAMI_BELGE_KARAKTER)
    eksik_sayfa = ek.pop("eksik_sayfa", False)
    if not metin.strip():
        raise ValueError(ek.get("uyari") or "Belgede okunabilir metin yok.")
    if baslangic >= len(metin):
        raise ValueError(f"baslangic ({baslangic}) belgenin sonunu geçiyor; okunan metin {len(metin)} karakter.")
    bitis = min(len(metin), baslangic + AZAMI_BELGE_KARAKTER)
    bolum = metin[baslangic:bitis]
    devami = bitis < len(metin) or eksik_sayfa

    parca_madde, son_madde = MADDE.get(uzunluk, MADDE["orta"])
    odak = (odak or "").strip()[:300]
    oz = _Ozetleyici(llm, ayarlar, p.name, odak)
    parcalar = parcala(bolum)

    if len(parcalar) == 1:
        bildir(f"{p.name} özetleniyor (tek bölüm)")
        ozet = oz.sor(_sistem(TEK_SISTEM, son_madde, odak),
                      f"Belge: {p.name}\n\n{parcalar[0]['metin']}")
        kademe = 0
    else:
        n = len(parcalar)
        ozetler = []
        for i, pr in enumerate(parcalar, 1):
            etiket = _etiket(i, n, pr["sayfa"])
            bildir(f"{p.name} özetleniyor: {etiket}")
            o = oz.sor(_sistem(PARCA_SISTEM, parca_madde, odak),
                       f"Belge: {p.name} — {etiket}\n\n{pr['metin']}")
            ozetler.append(f"[{etiket}]\n{o[:AZAMI_PARCA_OZETI]}")
        kademe = 0
        while sum(len(o) + 2 for o in ozetler) > BIRLESTIRME_SINIRI and len(ozetler) > 1 and kademe < AZAMI_KADEME:
            kademe += 1
            gruplar = _gruplar(ozetler, BIRLESTIRME_SINIRI)
            if len(gruplar) == 1:  # tek grup ama sınırı aşıyor: ikiye böl ki ilerlesin
                yari = len(ozetler) // 2
                gruplar = [ozetler[:yari], ozetler[yari:]]
            yeni = []
            bildir(f"{p.name}: bölüm özetleri birleştiriliyor ({kademe}. tur, {len(gruplar)} grup)")
            for g in gruplar:
                o = oz.sor(_sistem(ARA_SISTEM, son_madde, odak),
                           f"Belge: {p.name}\n\n" + "\n\n".join(g))
                ilk, son = g[0].split("]")[0].lstrip("["), g[-1].split("]")[0].lstrip("[")
                yeni.append(f"[{ilk} … {son}]\n{o[:AZAMI_PARCA_OZETI]}")
            ozetler = yeni
        bildir(f"{p.name}: son özet yazılıyor")
        ozet = oz.sor(_sistem(SON_SISTEM, son_madde, odak),
                      f"Belge: {p.name}\n\n" + "\n\n".join(ozetler))

    sonuc: dict[str, Any] = {"yol": str(p), "tur": p.suffix.lower().lstrip(".")}
    if devami:
        sonuc["devami_var"] = True
        sonuc["sonraki_baslangic"] = bitis
        sonuc["uyari"] = (f"Belgenin sadece {baslangic}-{bitis} karakter aralığı özetlendi. Kalanı için "
                          "belge_ozetle'yi baslangic=sonraki_baslangic ile tekrar çağır ya da kullanıcıya söyle.")
    sonuc["toplam_karakter"] = f"en az {len(metin)}" if eksik_sayfa else len(metin)
    sonuc["ozetlenen_aralik"] = f"{baslangic}-{bitis}"
    if "sayfa_sayisi" in ek:
        sonuc["sayfa_sayisi"] = ek["sayfa_sayisi"]
    sonuc["parca_sayisi"] = len(parcalar)
    sonuc["birlestirme_kademesi"] = kademe
    sonuc["model_cagrisi"] = oz.cagri
    sonuc["sure_sn"] = round(time.monotonic() - baslama_zamani, 1)
    sonuc["ozet"] = ozet
    return sonuc


def belge_araclari() -> list[Arac]:
    return [
        Arac(
            "belge_ozetle",
            "Belgeyi (PDF, Word, metin) baştan sona özetler. Özet isteğinde dosya_oku yerine bunu kullan.",
            belge_ozetle,
            {
                "type": "object",
                "properties": {
                    "yol": {"type": "string"},
                    "odak": {"type": "string", "description": "örn. tutarlar"},
                    "uzunluk": {"type": "string", "enum": ["kisa", "orta", "uzun"]},
                    "baslangic": {"type": "integer"},
                },
                "required": ["yol"],
            },
            llm_gerekir=True,
        )
    ]
