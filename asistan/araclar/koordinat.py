"""Koordinat dönüşümü: coğrafi (enlem/boylam) ↔ UTM (6°) ↔ TM 3° — bağımlılıksız, saf Python.

Karar (2026-12-29, NEXT_ACTIONS #35): pyproj YERİNE saf Python.
- pyproj Windows tekerleği + PROJ veritabanı kuruluma ~30 MB ekler; burada gereken tek şey aynı
  elipsoit üzerinde Transversal Merkatör izdüşümü. Bunun için Krüger serisinin 6. derece açılımı
  (Karney 2011, "Transverse Mercator with an accuracy of a few nanometers") yeterli: dilim içinde
  hata nanometre düzeyinde. Bulutta pyproj 3.8 ile karşılaştırıldı (tests/test_koordinat.py).
- Elipsoit: GRS80 (ITRF96 / TUSAGA-Aktif / Türkiye'deki TM3 paftaları). WGS84 ile farkı sadece
  basıklıkta (1/298.257222101 ↔ 1/298.257223563); kuzey yönünde en çok ~0,1 mm. Bu yüzden
  "WGS84 = GRS80" kabul edilir ve sonuçta yazılır.
- DESTEKLENMEZ (bilerek): ED50 (eski Hayford paftaları, ~100-200 m datum farkı, 7 parametreli
  dönüşüm gerekir), güney yarım küre, UTM bant harfleri. Bunlar istenirse açık Türkçe hata döner;
  yanlış sonuç üretilmez.

Tanımlar:
- UTM: dilim 1-60, orta meridyen = 6*dilim - 183, ölçek k0 = 0.9996, sağa öteleme 500 000 m.
- TM3: orta meridyen 3'ün katı (Türkiye: 27, 30, 33, 36, 39, 42, 45), k0 = 1, sağa öteleme 500 000 m.
- Kuzey öteleme 0 (kuzey yarım küre). "sağa" = doğu (Easting), "yukarı" = kuzey (Northing).
  Türkiye'de haritacılıkta Y = sağa, X = yukarı denir; karışmasın diye x/y adı kullanılmaz.

Hiçbir dosyaya dokunmaz, internete çıkmaz. Gerçek modelin bu aracı doğru seçtiği PC'de test EDİLMEDİ.
"""

from __future__ import annotations

import math
from typing import Any

from ..config import Ayarlar
from .kayit import Arac

# GRS80 (WGS84 ile mm altı aynı)
A_ELIPS = 6378137.0
F_ELIPS = 1 / 298.257222101
E2 = F_ELIPS * (2 - F_ELIPS)
E = math.sqrt(E2)
N = F_ELIPS / (2 - F_ELIPS)

SAGA_OTELEME = 500000.0
UTM_K0 = 0.9996
TM3_K0 = 1.0

TURLER = ("cografi", "utm", "tm3")


class KoordinatHatasi(ValueError):
    """Modele Türkçe dönen hata."""


def _katsayilar() -> tuple[float, list[float], list[float]]:
    n = N
    n2, n3, n4, n5, n6 = n**2, n**3, n**4, n**5, n**6
    a_ = A_ELIPS / (1 + n) * (1 + n2 / 4 + n4 / 64 + n6 / 256)
    alfa = [
        n / 2 - 2 / 3 * n2 + 5 / 16 * n3 + 41 / 180 * n4 - 127 / 288 * n5 + 7891 / 37800 * n6,
        13 / 48 * n2 - 3 / 5 * n3 + 557 / 1440 * n4 + 281 / 630 * n5 - 1983433 / 1935360 * n6,
        61 / 240 * n3 - 103 / 140 * n4 + 15061 / 26880 * n5 + 167603 / 181440 * n6,
        49561 / 161280 * n4 - 179 / 168 * n5 + 6601661 / 7257600 * n6,
        34729 / 80640 * n5 - 3418889 / 1995840 * n6,
        212378941 / 319334400 * n6,
    ]
    beta = [
        n / 2 - 2 / 3 * n2 + 37 / 96 * n3 - 1 / 360 * n4 - 81 / 512 * n5 + 96199 / 604800 * n6,
        1 / 48 * n2 + 1 / 15 * n3 - 437 / 1440 * n4 + 46 / 105 * n5 - 1118711 / 3870720 * n6,
        17 / 480 * n3 - 37 / 840 * n4 - 209 / 4480 * n5 + 5569 / 90720 * n6,
        4397 / 161280 * n4 - 11 / 504 * n5 - 830251 / 7257600 * n6,
        4583 / 161280 * n5 - 108847 / 3991680 * n6,
        20648693 / 638668800 * n6,
    ]
    return a_, alfa, beta


_A, _ALFA, _BETA = _katsayilar()


# ---------------------------------------------------------------- çekirdek


def ileri(enlem: float, boylam: float, orta: float, k0: float) -> tuple[float, float]:
    """(enlem, boylam) derece -> (sağa, yukarı) metre. Kuzey öteleme 0."""
    phi = math.radians(enlem)
    lam = math.radians(boylam - orta)
    sphi = math.sin(phi)
    t = math.sinh(math.atanh(sphi) - E * math.atanh(E * sphi))
    xi_ = math.atan2(t, math.cos(lam))
    eta_ = math.atanh(math.sin(lam) / math.sqrt(1 + t * t))
    xi, eta = xi_, eta_
    for j, a in enumerate(_ALFA, start=1):
        xi += a * math.sin(2 * j * xi_) * math.cosh(2 * j * eta_)
        eta += a * math.cos(2 * j * xi_) * math.sinh(2 * j * eta_)
    return SAGA_OTELEME + k0 * _A * eta, k0 * _A * xi


def geri(saga: float, yukari: float, orta: float, k0: float) -> tuple[float, float]:
    """(sağa, yukarı) metre -> (enlem, boylam) derece."""
    xi = yukari / (k0 * _A)
    eta = (saga - SAGA_OTELEME) / (k0 * _A)
    xi_, eta_ = xi, eta
    for j, b in enumerate(_BETA, start=1):
        xi_ -= b * math.sin(2 * j * xi) * math.cosh(2 * j * eta)
        eta_ -= b * math.cos(2 * j * xi) * math.sinh(2 * j * eta)
    sinh_eta = math.sinh(eta_)
    tau_ = math.sin(xi_) / math.sqrt(sinh_eta**2 + math.cos(xi_) ** 2)
    lam = math.atan2(sinh_eta, math.cos(xi_))
    # τ' -> τ (Karney 2011, Newton yöntemi)
    tau = tau_
    for _ in range(10):
        sigma = math.sinh(E * math.atanh(E * tau / math.sqrt(1 + tau * tau)))
        tau_i = tau * math.sqrt(1 + sigma * sigma) - sigma * math.sqrt(1 + tau * tau)
        d = ((tau_ - tau_i) / math.sqrt(1 + tau_i * tau_i)
             * (1 + (1 - E2) * tau * tau) / ((1 - E2) * math.sqrt(1 + tau * tau)))
        tau += d
        if abs(d) < 1e-14:
            break
    return math.degrees(math.atan(tau)), orta + math.degrees(lam)


# ---------------------------------------------------------------- dilimler


def utm_orta(dilim: int) -> float:
    return 6.0 * dilim - 183.0


def utm_dilimi(boylam: float) -> int:
    return min(60, int(math.floor((boylam + 180.0) / 6.0)) + 1)


def tm3_orta_meridyeni(boylam: float) -> int:
    return int(round(boylam / 3.0)) * 3


def _dilim_dogrula(tur: str, dilim: Any, ad: str) -> float:
    """Verilen dilimi orta meridyene çevirir."""
    if dilim is None:
        raise KoordinatHatasi(
            f"'{ad}' gerekli: " + ("UTM dilim numarası (Türkiye: 35, 36, 37, 38)." if tur == "utm"
                                   else "TM3 orta meridyeni (Türkiye: 27, 30, 33, 36, 39, 42, 45)."))
    if isinstance(dilim, bool) or not isinstance(dilim, int):
        raise KoordinatHatasi(f"'{ad}' tam sayı olmalı.")
    if tur == "utm":
        if not 1 <= dilim <= 60:
            raise KoordinatHatasi(f"UTM dilimi 1-60 arasında olmalı (Türkiye: 35-38), gelen: {dilim}.")
        return utm_orta(dilim)
    if dilim % 3 != 0 or not -180 <= dilim <= 180:
        raise KoordinatHatasi(
            f"TM3 için '{ad}' orta meridyen olmalı (3'ün katı: 27, 30, 33, 36, 39, 42, 45), gelen: {dilim}. "
            "UTM dilim numarası verdiysen girdi/cikti 'utm' olmalı.")
    return float(dilim)


def _sayi(deger: Any, ad: str) -> float:
    if deger is None:
        raise KoordinatHatasi(f"'{ad}' gerekli.")
    if isinstance(deger, bool):
        raise KoordinatHatasi(f"'{ad}' sayı olmalı.")
    if isinstance(deger, str):
        s = deger.strip().replace(" ", "")
        if s.count(",") == 1 and "." not in s:
            s = s.replace(",", ".")
        try:
            deger = float(s)
        except ValueError:
            raise KoordinatHatasi(
                f"'{ad}' ondalık sayı olmalı (örn. 39.925). Derece-dakika-saniyeyi önce ondalığa çevir: "
                "derece + dakika/60 + saniye/3600.") from None
    x = float(deger)
    if not math.isfinite(x):
        raise KoordinatHatasi(f"'{ad}' geçerli bir sayı değil.")
    return x


def dms(derece: float, pozitif: str, negatif: str) -> str:
    """39.925 -> 39° 55' 30.0000\" K"""
    yon = pozitif if derece >= 0 else negatif
    d = abs(derece)
    toplam_sn = round(d * 3600, 4)
    der = int(toplam_sn // 3600)
    dk = int((toplam_sn - der * 3600) // 60)
    sn = toplam_sn - der * 3600 - dk * 60
    return f"{der}° {dk:02d}' {sn:07.4f}\" {yon}"


# ---------------------------------------------------------------- araç


def koordinat_cevir(ayarlar: Ayarlar | None = None, *, girdi: str, cikti: str,
                    enlem: Any = None, boylam: Any = None, saga: Any = None, yukari: Any = None,
                    dilim: int | None = None, hedef_dilim: int | None = None) -> dict:
    if girdi not in TURLER or cikti not in TURLER:
        raise KoordinatHatasi(f"girdi/cikti şunlardan biri olmalı: {list(TURLER)}")
    uyarilar: list[str] = []

    # 1) Girdiyi coğrafi koordinata çevir
    if girdi == "cografi":
        enl = _sayi(enlem, "enlem")
        boy = _sayi(boylam, "boylam")
        if not -90 <= enl <= 90:
            raise KoordinatHatasi(f"Enlem -90 ile 90 arasında olmalı, gelen: {enl}. Enlem/boylam yer değiştirmiş olabilir.")
        if not -180 <= boy <= 180:
            raise KoordinatHatasi(f"Boylam -180 ile 180 arasında olmalı, gelen: {boy}.")
        if saga is not None or yukari is not None:
            raise KoordinatHatasi("girdi 'cografi' ise enlem ve boylam ver; saga/yukari verme.")
    else:
        sg = _sayi(saga, "saga")
        yk = _sayi(yukari, "yukari")
        if enlem is not None or boylam is not None:
            raise KoordinatHatasi(f"girdi '{girdi}' ise saga ve yukari ver; enlem/boylam verme.")
        if not 0 <= yk <= 9_400_000:
            raise KoordinatHatasi(
                f"yukari (kuzey) 0 ile 9.400.000 m arasında olmalı, gelen: {yk}. Türkiye'de ~3.970.000-4.690.000. "
                "saga/yukari yer değiştirmiş olabilir (Türkiye'de Y=sağa, X=yukarı).")
        if not 100_000 <= sg <= 900_000:
            raise KoordinatHatasi(
                f"saga (doğu) 100.000 ile 900.000 m arasında olmalı, gelen: {sg}. "
                "Başında dilim numarası varsa (örn. 36500000) onu çıkar; saga/yukari yer değiştirmiş olabilir.")
        orta = _dilim_dogrula(girdi, dilim, "dilim")
        k0 = UTM_K0 if girdi == "utm" else TM3_K0
        enl, boy = geri(sg, yk, orta, k0)
        if boy > 180:
            boy -= 360
        if boy < -180:
            boy += 360

    # 2) Coğrafiden çıktıya
    sonuc: dict[str, Any] = {"girdi": girdi, "cikti": cikti}
    if cikti == "cografi":
        sonuc.update({
            "enlem": round(enl, 9), "boylam": round(boy, 9),
            "enlem_dms": dms(enl, "K", "G"), "boylam_dms": dms(boy, "D", "B"),
        })
    else:
        if enl < 0:
            raise KoordinatHatasi("Güney yarım küre desteklenmiyor (sadece kuzey, kuzey öteleme 0).")
        if cikti == "utm" and enl > 84:
            raise KoordinatHatasi("UTM 84° kuzeyin ötesinde tanımlı değil.")
        if hedef_dilim is None:
            hedef_dilim = utm_dilimi(boy) if cikti == "utm" else tm3_orta_meridyeni(boy)
        orta = _dilim_dogrula(cikti, hedef_dilim, "hedef_dilim")
        fark = abs(((boy - orta) + 180) % 360 - 180)
        sinir = 3.0 if cikti == "utm" else 1.5
        if fark > sinir + 0.5:
            uyarilar.append(
                f"Nokta orta meridyenden {fark:.2f}° uzakta (dilim genişliği ±{sinir}°): standart dışı; "
                "matematik doğru ama haritadaki paftayla uyuşmayabilir.")
        if fark > 30:
            raise KoordinatHatasi(f"Nokta orta meridyene çok uzak ({fark:.1f}°); doğru dilimi ver ya da boş bırak.")
        k0 = UTM_K0 if cikti == "utm" else TM3_K0
        sg2, yk2 = ileri(enl, boy, orta, k0)
        sonuc.update({"saga": round(sg2, 3), "yukari": round(yk2, 3)})
        if cikti == "utm":
            sonuc["dilim"] = hedef_dilim
        sonuc["orta_meridyen"] = int(orta)
    sonuc["elipsoit"] = "GRS80 (ITRF96/TUSAGA) = WGS84 (fark < 1 mm)"
    if girdi != "cografi" or cikti != "cografi":
        sonuc["not"] = "ED50 (eski pafta) koordinatı değildir; ED50 ile ~100-200 m fark olur."
    if uyarilar:
        sonuc["uyarilar"] = uyarilar
    return sonuc


def _koordinat_arac(ayarlar: Ayarlar, **arg: Any) -> dict:
    return koordinat_cevir(ayarlar, **arg)


def koordinat_araclari() -> list[Arac]:
    sayi = {"type": "number"}
    tur = {"type": "string", "enum": list(TURLER)}
    tam = {"type": "integer"}
    return [
        Arac("koordinat_cevir",
             "Koordinat çevirir (GRS80=WGS84): cografi (ondalık derece) ↔ utm ↔ tm3. saga=doğu(Y), yukari=kuzey(X). "
             "dilim: UTM no ya da TM3 orta meridyen.",
             _koordinat_arac,
             {"type": "object",
              "properties": {"girdi": tur, "cikti": tur, "enlem": sayi, "boylam": sayi,
                             "saga": sayi, "yukari": sayi, "dilim": tam, "hedef_dilim": tam},
              "required": ["girdi", "cikti"]}),
    ]
