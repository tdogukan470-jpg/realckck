"""Türkiye resmi tatilleri ve iş günü hesabı (tarih_hesapla kullanır).

Kaynak: 2394 sayılı Ulusal Bayram ve Genel Tatiller Hakkında Kanun (sabit günler) ve Diyanet'in
dini günler takvimi (Ramazan/Kurban Bayramı). Dini bayramlar ay takvimine bağlı olduğu için
tablo hâlinde tutulur:
  - 2024-2027: Diyanet takvimiyle aynı (2026 ve 2027 haber sitelerindeki Diyanet listesiyle
    2026-12-25'te karşılaştırıldı; 2024-2025 geçmiş yıllar).
  - 2028-2030: TAHMİN (hicri takvim hesabı), Diyanet listesiyle doğrulanmadı; ±1 gün sapabilir.
    Sonuçta "kesin": False ve uyarı olarak görünür.
Tabloda olmayan yıllar için sadece sabit tatiller düşülür ve uyarı verilir.

Arife günleri ve 28 Ekim YARIM gündür (13.00'ten sonra tatil): iş günü sayılır, ayrıca listelenir.
Hükümetin sonradan verdiği idari izinler (köprü günleri) resmi tatil değildir; istenirse config'te
`ek_tatiller` ile eklenebilir.
"""
from __future__ import annotations

from datetime import date, timedelta

SABIT_TATILLER = {
    (1, 1): "Yılbaşı",
    (4, 23): "Ulusal Egemenlik ve Çocuk Bayramı",
    (5, 1): "Emek ve Dayanışma Günü",
    (5, 19): "Atatürk'ü Anma, Gençlik ve Spor Bayramı",
    (7, 15): "Demokrasi ve Millî Birlik Günü",  # 2017'den beri
    (8, 30): "Zafer Bayramı",
    (10, 29): "Cumhuriyet Bayramı",
}
YARIM_SABIT = {(10, 28): "Cumhuriyet Bayramı arifesi"}

# yıl: (Ramazan Bayramı 1. gün, Kurban Bayramı 1. gün, Diyanet takvimiyle doğrulandı mı)
DINI_BAYRAMLAR: dict[int, tuple[date, date, bool]] = {
    2024: (date(2024, 4, 10), date(2024, 6, 16), True),
    2025: (date(2025, 3, 30), date(2025, 6, 6), True),
    2026: (date(2026, 3, 20), date(2026, 5, 27), True),
    2027: (date(2027, 3, 9), date(2027, 5, 16), True),
    2028: (date(2028, 2, 26), date(2028, 5, 5), False),
    2029: (date(2029, 2, 14), date(2029, 4, 24), False),
    2030: (date(2030, 2, 4), date(2030, 4, 13), False),
}
RAMAZAN_GUN, KURBAN_GUN = 3, 4


def yil_tatilleri(yil: int, ek: tuple[date, ...] | list[date] = ()) -> list[dict]:
    """Yılın resmi tatilleri, tarih sırasıyla. tur: 'tam' ya da 'yarim'. Aynı güne iki tatil
    denk gelirse (örn. 19 Mayıs 2027 = Kurban 4. gün) tek satırda adlar birleştirilir."""
    gunler: dict[date, dict] = {}

    def ekle(g: date, ad: str, tur: str, kesin: bool = True) -> None:
        if g.year != yil:
            return
        var = gunler.get(g)
        if var is None:
            gunler[g] = {"tarih": g, "ad": ad, "tur": tur, "kesin": kesin}
            return
        var["ad"] += " + " + ad
        if tur == "tam":
            var["tur"] = "tam"
        var["kesin"] = var["kesin"] and kesin

    for (ay, gun), ad in SABIT_TATILLER.items():
        if (ay, gun) == (7, 15) and yil < 2017:
            continue
        ekle(date(yil, ay, gun), ad, "tam")
    for (ay, gun), ad in YARIM_SABIT.items():
        ekle(date(yil, ay, gun), ad, "yarim")
    # Bir yılın bayramı önceki/sonraki yılın tablosundan da gelebilir (arife 31 Aralık gibi) → komşuları da gez.
    for y in (yil - 1, yil, yil + 1):
        kayit = DINI_BAYRAMLAR.get(y)
        if not kayit:
            continue
        ramazan, kurban, kesin = kayit
        ekle(ramazan - timedelta(days=1), "Ramazan Bayramı arifesi", "yarim", kesin)
        for i in range(RAMAZAN_GUN):
            ekle(ramazan + timedelta(days=i), f"Ramazan Bayramı {i + 1}. gün", "tam", kesin)
        ekle(kurban - timedelta(days=1), "Kurban Bayramı arifesi", "yarim", kesin)
        for i in range(KURBAN_GUN):
            ekle(kurban + timedelta(days=i), f"Kurban Bayramı {i + 1}. gün", "tam", kesin)
    for g in ek:
        ekle(g, "Ek tatil (config)", "tam")
    return [gunler[g] for g in sorted(gunler)]


def yil_uyarisi(yil: int) -> str | None:
    kayit = DINI_BAYRAMLAR.get(yil)
    if kayit is None:
        return (f"{yil} yılının Ramazan/Kurban Bayramı tarihleri tabloda yok; o yıl için sadece sabit "
                f"tatiller düşüldü.")
    if not kayit[2]:
        return (f"{yil} yılı dini bayram tarihleri tahmindir (Diyanet takvimiyle doğrulanmadı, ±1 gün "
                f"sapabilir).")
    return None


def _pzt_cuma(bas: date, bit: date) -> int:
    """[bas, bit) aralığındaki Pazartesi-Cuma sayısı."""
    gun = (bit - bas).days
    if gun <= 0:
        return 0
    tam_hafta, kalan = divmod(gun, 7)
    sayi = tam_hafta * 5
    for i in range(kalan):
        if (bas + timedelta(days=tam_hafta * 7 + i)).weekday() < 5:
            sayi += 1
    return sayi


def _aralik_tatilleri(bas: date, bit: date, ek) -> list[dict]:
    """[bas, bit) içindeki hafta içine düşen tatiller (tam ve yarım)."""
    sonuc = []
    for yil in range(bas.year, bit.year + 1):
        for t in yil_tatilleri(yil, ek):
            if bas <= t["tarih"] < bit and t["tarih"].weekday() < 5:
                sonuc.append(t)
    return sonuc


def is_gunu_say(bas: date, bit: date, ek=()) -> dict:
    """[bas, bit) aralığında iş günü: Pazartesi-Cuma eksi hafta içine düşen tam gün resmi tatiller."""
    pzt_cuma = _pzt_cuma(bas, bit)
    tatiller = _aralik_tatilleri(bas, bit, ek)
    tam = [t for t in tatiller if t["tur"] == "tam"]
    yarim = [t for t in tatiller if t["tur"] == "yarim"]
    uyarilar = [u for u in (yil_uyarisi(y) for y in range(bas.year, bit.year + 1)) if u]
    return {"is_gunu": pzt_cuma - len(tam), "pzt_cuma": pzt_cuma, "tam": tam, "yarim": yarim,
            "uyarilar": uyarilar}


def is_gunu_mu(g: date, ek=()) -> bool:
    if g.weekday() >= 5:
        return False
    return not any(t["tarih"] == g and t["tur"] == "tam" for t in yil_tatilleri(g.year, ek))


def is_gunu_ilerle(bas: date, adet: int, ek=()) -> tuple[date, list[dict], list[str]]:
    """bas'tan sonraki (adet < 0 ise önceki) |adet|. iş günü. bas'ın kendisi sayılmaz.
    Dönüş: (tarih, atlanan hafta içi tam tatiller, uyarılar)."""
    adim = 1 if adet >= 0 else -1
    kalan = abs(adet)
    g = bas
    atlanan: list[dict] = []
    yil_onbellek: dict[int, dict[date, dict]] = {}
    yillar = {bas.year}
    while kalan:
        g += timedelta(days=adim)
        yillar.add(g.year)
        if g.weekday() >= 5:
            continue
        if g.year not in yil_onbellek:
            yil_onbellek[g.year] = {t["tarih"]: t for t in yil_tatilleri(g.year, ek) if t["tur"] == "tam"}
        tatil = yil_onbellek[g.year].get(g)
        if tatil:
            atlanan.append(tatil)
            continue
        kalan -= 1
    uyarilar = [u for u in (yil_uyarisi(y) for y in sorted(yillar)) if u]
    return g, atlanan, uyarilar
