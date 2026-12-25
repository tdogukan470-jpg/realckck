"""Kesin hesap araçları: hesapla, birim_cevir, geometri, yuzde_hesapla, tarih_hesapla.

Neden: 7-8B modeller kafadan aritmetikte sık hata yapar. Model sayıları bu araçlara verir,
sonucu Python hesaplar.

Güvenlik (değiştirilemez):
- `eval`/`exec`/`compile` YOK. İfade `ast.parse(mode="eval")` ile ağaca çevrilir ve sadece izin
  listesindeki düğümler (sayı, + - * / // % **, parantez, izinli fonksiyon adları, pi/e) yürütülür.
  Öznitelik erişimi, indeks, lambda, karşılaştırma, değişken atama vb. reddedilir.
- Büyük sayı saldırısına karşı sınırlar: ifade ≤ 500 karakter, ≤ 300 AST düğümü, ara sonuç ≤ 14.000 bit (≈4200 basamak),
  üs ≤ 10.000, faktöriyel ≤ 1000.
- Hiçbir dosyaya dokunmaz, internete çıkmaz.

Kesinlik: + - * / ve tam sayı üsleri `fractions.Fraction` ile yapılır (0.1 + 0.2 = 0.3 tam).
Kök, trigonometri, logaritma, π içeren işlemler float'tır (≈15 anlamlı basamak); sonuçta
`kesin: false` olarak işaretlenir.

Linux'ta pytest ile test edildi; gerçek modelin bu araçları doğru seçtiği PC'de test EDİLMEDİ.
"""

from __future__ import annotations

import ast
import math
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction
from typing import Any

from ..config import Ayarlar
from .kayit import Arac

AZAMI_IFADE = 500
AZAMI_DUGUM = 300
AZAMI_BIT = 14000  # ≈ 4200 basamak (Python int→metin sınırı 4300)
AZAMI_US = 10000
AZAMI_FAKTORIYEL = 1000
VARSAYILAN_BASAMAK = 10

Sayi = Fraction | float


class HesapHatasi(ValueError):
    """Modele Türkçe olarak dönen hesap hatası."""


# ---------------------------------------------------------------- sayı yardımcıları


def _kesire(x: Any) -> Fraction:
    """int/float/str -> Fraction. float'lar kısa ondalık gösterimleriyle alınır (0.1 -> 1/10)."""
    if isinstance(x, bool):
        raise HesapHatasi("Sayı yerine true/false geldi.")
    if isinstance(x, Fraction):
        return x
    if isinstance(x, int):
        return Fraction(x)
    if isinstance(x, float):
        if not math.isfinite(x):
            raise HesapHatasi("Sonsuz ya da tanımsız sayı.")
        return Fraction(repr(x))
    if isinstance(x, str):
        s = tr_sayi_metni(x)
        try:
            return Fraction(s)
        except (ValueError, ZeroDivisionError):
            raise HesapHatasi(f"Sayı anlaşılmadı: '{x}'. Örnek: 1250, 3.5, 3,5 ya da 1.234,56") from None
    raise HesapHatasi(f"Sayı bekleniyordu, gelen: {type(x).__name__}")


def tr_sayi_metni(s: str) -> str:
    """'1.234,56' -> '1234.56', '3,5' -> '3.5', '12.345.678' -> '12345678'. '1.25' olduğu gibi kalır."""
    s = s.strip().replace(" ", "").replace(" ", "")
    if re.fullmatch(r"[-+]?\d{1,3}(\.\d{3})+(,\d+)?", s):
        return s.replace(".", "").replace(",", ".")
    if re.fullmatch(r"[-+]?\d+,\d+", s):
        return s.replace(",", ".")
    return s


def _float(x: Sayi) -> float:
    try:
        return float(x)
    except OverflowError:
        raise HesapHatasi("Sayı çok büyük.") from None


def _boyut_denetle(x: Sayi) -> Sayi:
    if isinstance(x, Fraction):
        if x.numerator.bit_length() > AZAMI_BIT or x.denominator.bit_length() > AZAMI_BIT:
            raise HesapHatasi("Ara sonuç çok büyük (yaklaşık 4200 basamaktan fazla).")
        return x
    if not math.isfinite(x):
        raise HesapHatasi("Sonuç tanımsız ya da sonsuz (çok büyük sayı, 0'a bölme ya da tanım dışı değer).")
    return x


def _tr_bicim(d: Decimal) -> str:
    """Decimal -> '1.234.567,89' (Türkçe binlik nokta, ondalık virgül)."""
    isaret = "-" if d < 0 else ""
    metin = format(abs(d), "f")
    tam, _, kesir = metin.partition(".")
    gruplu = ""
    while len(tam) > 3:
        gruplu = "." + tam[-3:] + gruplu
        tam = tam[:-3]
    gruplu = tam + gruplu
    return isaret + gruplu + ("," + kesir if kesir else "")


def sonuc_bicimle(x: Sayi, basamak: int = VARSAYILAN_BASAMAK) -> dict:
    """Hesap sonucunu modele uygun hâle getirir: sayi (JSON), metin (Türkçe), kesin mi."""
    basamak = max(0, min(int(basamak), 30))
    with localcontext() as ctx:
        ctx.prec = 120
        if isinstance(x, Fraction):
            if abs(x) >= 10**30:
                s = str(abs(x.numerator) // x.denominator)
                bilimsel = f"{'-' if x < 0 else ''}{s[0]},{s[1:6]}×10^{len(s) - 1}"
                return {"sayi": None, "metin": bilimsel, "basamak_sayisi": len(s), "kesin": False,
                        "not": "Sonuç çok büyük; bilimsel gösterimle kısaltıldı."}
            d = Decimal(x.numerator) / Decimal(x.denominator)
        else:
            _boyut_denetle(x)
            if abs(x) >= 1e30:
                return {"sayi": x, "metin": f"{x:.6e}".replace(".", ","), "kesin": False,
                        "not": "Yaklaşık değer (ondalıklı hesap, ~15 anlamlı basamak)."}
            d = Decimal(repr(x))
        yuvarli = d.quantize(Decimal(1).scaleb(-basamak), rounding=ROUND_HALF_UP)
        kesin = isinstance(x, Fraction) and Fraction(yuvarli) == x
        yuvarli = yuvarli.normalize()
        if yuvarli == yuvarli.to_integral_value():
            yuvarli = yuvarli.quantize(Decimal(1))
        if yuvarli == 0:
            yuvarli = Decimal(0)
        sayi: int | float = int(yuvarli) if yuvarli == yuvarli.to_integral_value() else float(yuvarli)
        sonuc: dict[str, Any] = {"sayi": sayi, "metin": _tr_bicim(yuvarli), "kesin": kesin}
    if isinstance(x, float):
        sonuc["not"] = "Yaklaşık değer (kök/trigonometri/logaritma/π, ~15 anlamlı basamak)."
    elif not kesin:
        if x.denominator < 10**6:
            sonuc["kesir"] = f"{x.numerator}/{x.denominator}"
        sonuc["not"] = f"Devirli/uzun ondalık; {basamak} basamağa yuvarlandı."
    return sonuc


# ---------------------------------------------------------------- güvenli ifade değerlendirici


def _tam_mi(x: Sayi) -> bool:
    return isinstance(x, Fraction) and x.denominator == 1


def _tam(x: Sayi, ad: str) -> int:
    if isinstance(x, float):
        if not x.is_integer():
            raise HesapHatasi(f"{ad} tam sayı ister.")
        return int(x)
    if x.denominator != 1:
        raise HesapHatasi(f"{ad} tam sayı ister.")
    return x.numerator


def _kok(x: Sayi) -> Sayi:
    if x < 0:
        raise HesapHatasi("Negatif sayının karekökü gerçel sayı değil.")
    if isinstance(x, Fraction):
        p, q = math.isqrt(x.numerator), math.isqrt(x.denominator)
        if p * p == x.numerator and q * q == x.denominator:
            return Fraction(p, q)
    return math.sqrt(_float(x))


def _kup_kok(x: Sayi) -> Sayi:
    if isinstance(x, Fraction):
        for parca in (x.numerator, x.denominator):
            if parca.bit_length() > 2000:
                break
        else:
            p = round(abs(x.numerator) ** (1 / 3)) if x.numerator else 0
            q = round(x.denominator ** (1 / 3))
            for pp in (p - 1, p, p + 1):
                for qq in (q - 1, q, q + 1):
                    if qq > 0 and pp >= 0 and pp**3 == abs(x.numerator) and qq**3 == x.denominator:
                        return Fraction(pp if x >= 0 else -pp, qq)
    f = _float(x)
    return math.copysign(abs(f) ** (1 / 3), f)


def _yuvarla(x: Sayi, n: Sayi = Fraction(0)) -> Sayi:
    """Okuldaki gibi yuvarlar (2,5 -> 3, -2,5 -> -3), Python'un 'bankacı yuvarlaması' (2,5 -> 2) değil."""
    nn = _tam(n, "yuvarla'nın basamak sayısı")
    if not -30 <= nn <= 30:
        raise HesapHatasi("yuvarla basamak sayısı -30 ile 30 arasında olmalı.")
    k = _kesire(x)
    carpan = Fraction(10) ** nn
    sonuc = math.floor(abs(k) * carpan + Fraction(1, 2)) / carpan
    sonuc = -sonuc if k < 0 else sonuc
    return sonuc if isinstance(x, Fraction) else _float(sonuc)


def _log(x: Sayi, taban: Sayi | None = None) -> float:
    if x <= 0:
        raise HesapHatasi("Logaritma sadece pozitif sayılar için tanımlı.")
    if taban is None:
        return math.log10(_float(x))
    if taban <= 0 or taban == 1:
        raise HesapHatasi("Logaritma tabanı pozitif ve 1'den farklı olmalı.")
    return math.log(_float(x), _float(taban))


def _ln(x: Sayi) -> float:
    if x <= 0:
        raise HesapHatasi("ln sadece pozitif sayılar için tanımlı.")
    return math.log(_float(x))


def _faktoriyel(n: Sayi) -> Fraction:
    nn = _tam(n, "faktöriyel")
    if nn < 0:
        raise HesapHatasi("Negatif sayının faktöriyeli yok.")
    if nn > AZAMI_FAKTORIYEL:
        raise HesapHatasi(f"Faktöriyel en fazla {AZAMI_FAKTORIYEL} için hesaplanır.")
    return Fraction(math.factorial(nn))


def _komb(n: Sayi, r: Sayi) -> Fraction:
    nn, rr = _tam(n, "kombinasyon"), _tam(r, "kombinasyon")
    if nn < 0 or rr < 0 or nn > 100000:
        raise HesapHatasi("Kombinasyon için 0 ≤ r, n ≤ 100000 olmalı.")
    return Fraction(math.comb(nn, rr))


def _perm(n: Sayi, r: Sayi) -> Fraction:
    nn, rr = _tam(n, "permütasyon"), _tam(r, "permütasyon")
    if nn < 0 or rr < 0 or nn > 100000:
        raise HesapHatasi("Permütasyon için 0 ≤ r, n ≤ 100000 olmalı.")
    return Fraction(math.perm(nn, rr))


def _trig(f, ters: bool = False):
    def calis(x: Sayi) -> float:
        if ters:
            try:
                return math.degrees(f(_float(x)))
            except ValueError:
                raise HesapHatasi("Ters trigonometri için değer -1 ile 1 arasında olmalı.") from None
        derece = _float(x)
        # Tam açılarda kayan nokta gürültüsünü temizle: sin(180) = 0, cos(90) = 0, tan(45) = 1.
        sonuc = f(math.radians(derece))
        if abs(sonuc) < 1e-12:
            return 0.0
        if abs(sonuc) > 1e15:
            raise HesapHatasi("tan bu açıda tanımsız (90°, 270°...).")
        yuvarli = round(sonuc, 12)
        return yuvarli if abs(yuvarli - sonuc) < 1e-13 else sonuc
    return calis


def _ortalama(*xs: Sayi) -> Sayi:
    if not xs:
        raise HesapHatasi("ortalama en az bir sayı ister.")
    return _topla(*xs) / len(xs)


def _topla(*xs: Sayi) -> Sayi:
    toplam: Sayi = Fraction(0)
    for x in xs:
        toplam = toplam + x
    return toplam


def _ebob(*xs: Sayi) -> Fraction:
    return Fraction(math.gcd(*[_tam(x, "ebob") for x in xs]))


def _ekok(*xs: Sayi) -> Fraction:
    return Fraction(math.lcm(*[_tam(x, "ekok") for x in xs]))


def _mod(a: Sayi, b: Sayi) -> Sayi:
    if b == 0:
        raise HesapHatasi("Sıfıra bölme (mod).")
    return a % b


def _taban(x: Sayi) -> Fraction:
    return Fraction(math.floor(x))


def _tavan(x: Sayi) -> Fraction:
    return Fraction(math.ceil(x))


def _derece_radyan(x: Sayi) -> float:
    return math.radians(_float(x))


def _radyan_derece(x: Sayi) -> float:
    return math.degrees(_float(x))


# ad -> (fonksiyon, en az argüman, en çok argüman (None = sınırsız))
FONKSIYONLAR: dict[str, tuple[Any, int, int | None]] = {
    "kok": (_kok, 1, 1), "karekok": (_kok, 1, 1), "sqrt": (_kok, 1, 1),
    "kupkok": (_kup_kok, 1, 1), "cbrt": (_kup_kok, 1, 1),
    "mutlak": (abs, 1, 1), "abs": (abs, 1, 1),
    "yuvarla": (_yuvarla, 1, 2), "round": (_yuvarla, 1, 2),
    "taban": (_taban, 1, 1), "floor": (_taban, 1, 1),
    "tavan": (_tavan, 1, 1), "ceil": (_tavan, 1, 1),
    "min": (lambda *xs: min(xs), 1, None), "max": (lambda *xs: max(xs), 1, None),
    "toplam": (_topla, 1, None), "sum": (_topla, 1, None),
    "ortalama": (_ortalama, 1, None), "avg": (_ortalama, 1, None),
    "sin": (_trig(math.sin), 1, 1), "cos": (_trig(math.cos), 1, 1), "tan": (_trig(math.tan), 1, 1),
    "asin": (_trig(math.asin, True), 1, 1), "acos": (_trig(math.acos, True), 1, 1),
    "atan": (_trig(math.atan, True), 1, 1),
    "radyan": (_derece_radyan, 1, 1), "derece": (_radyan_derece, 1, 1),
    "log": (_log, 1, 2), "ln": (_ln, 1, 1),
    "exp": (lambda x: math.exp(_float(x)), 1, 1),
    "faktoriyel": (_faktoriyel, 1, 1), "factorial": (_faktoriyel, 1, 1),
    "kombinasyon": (_komb, 2, 2), "C": (_komb, 2, 2),
    "permutasyon": (_perm, 2, 2), "P": (_perm, 2, 2),
    "mod": (_mod, 2, 2), "ebob": (_ebob, 1, None), "gcd": (_ebob, 1, None),
    "ekok": (_ekok, 1, None), "lcm": (_ekok, 1, None),
}

SABITLER: dict[str, float] = {"pi": math.pi, "e": math.e}


def _on_isle(ifade: str) -> str:
    """Kullanıcı/model yazımını Python sözdizimine çevirir."""
    s = ifade.strip()
    if s.startswith("="):  # Excel alışkanlığı
        s = s[1:]
    for eski, yeni in (("×", "*"), ("·", "*"), ("÷", "/"), ("−", "-"), ("π", "pi"), ("^", "**"),
                       ("²", "**2"), ("³", "**3"), ("√", "kok")):
        s = s.replace(eski, yeni)
    s = re.sub(r"kok\s*(\d+(?:\.\d+)?)", r"kok(\1)", s)
    # Önek yüzde: '1500 * %18' -> 1500 * (18/100). '10 % 3' (mod) dokunulmaz.
    s = re.sub(r"(^|[-+*/(,]\s*)%\s*(\d+(?:[.,]\d+)?)", lambda m: f"{m.group(1)}({m.group(2).replace(',', '.')}/100)", s)
    # Türkçe sayı yazımı ('1.234,56', '3,5', '12.345.678') SADECE ifadede fonksiyon çağrısı yoksa çevrilir:
    # fonksiyonlarda virgül argüman ayırıcıdır ('yuvarla(1.005,2)' = 1.005'i 2 basamağa yuvarla).
    if not re.search(r"[A-Za-z_]\w*\s*\(", s):
        s = re.sub(r"(?<![\w.])\d{1,3}(?:\.\d{3})+,\d+(?![\w.])", lambda m: tr_sayi_metni(m.group(0)), s)
        s = re.sub(r"(?<![\w.,])\d{1,3}(?:\.\d{3}){2,}(?![\w.,])", lambda m: m.group(0).replace(".", ""), s)
        s = re.sub(r"(?<=\d),(?=\d)", ".", s)
    return s


class _Degerlendirici:
    def __init__(self):
        self.yaklasik = False

    def __call__(self, dugum: ast.AST) -> Sayi:
        return _boyut_denetle(self._d(dugum))

    def _d(self, n: ast.AST) -> Sayi:
        if isinstance(n, ast.Expression):
            return self(n.body)
        if isinstance(n, ast.Constant):
            if isinstance(n.value, bool) or not isinstance(n.value, (int, float)):
                raise HesapHatasi(f"İfadede sayı olmayan değer var: {n.value!r}")
            return _kesire(n.value)
        if isinstance(n, ast.Name):
            if n.id in SABITLER:
                self.yaklasik = True
                return SABITLER[n.id]
            if n.id in FONKSIYONLAR:
                raise HesapHatasi(f"'{n.id}' bir fonksiyon; parantezle kullan, örn. {n.id}(9).")
            raise HesapHatasi(f"Bilinmeyen ad: '{n.id}'. İfadede sadece sayılar, pi, e ve izinli fonksiyonlar olabilir.")
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            x = self(n.operand)
            return x if isinstance(n.op, ast.UAdd) else -x
        if isinstance(n, ast.BinOp):
            return self._ikili(n)
        if isinstance(n, ast.Call):
            if not isinstance(n.func, ast.Name) or n.func.id not in FONKSIYONLAR:
                ad = n.func.id if isinstance(n.func, ast.Name) else "?"
                raise HesapHatasi(f"İzin verilmeyen fonksiyon: '{ad}'. İzinliler: {', '.join(sorted(FONKSIYONLAR))}")
            if n.keywords:
                raise HesapHatasi("Fonksiyonlarda ad=değer biçiminde argüman kullanılmaz.")
            f, en_az, en_cok = FONKSIYONLAR[n.func.id]
            if len(n.args) < en_az or (en_cok is not None and len(n.args) > en_cok):
                raise HesapHatasi(f"'{n.func.id}' yanlış sayıda argüman aldı ({len(n.args)}).")
            argumanlar = [self(a) for a in n.args]
            try:
                sonuc = f(*argumanlar)
            except HesapHatasi:
                raise
            except OverflowError:
                raise HesapHatasi(f"'{n.func.id}' sonucu çok büyük.") from None
            except (ValueError, ArithmeticError):
                raise HesapHatasi(f"'{n.func.id}' bu değer için tanımsız.") from None
            if isinstance(sonuc, int) and not isinstance(sonuc, bool):
                sonuc = Fraction(sonuc)
            if isinstance(sonuc, float):
                self.yaklasik = True
            return sonuc
        raise HesapHatasi(f"İfadede izin verilmeyen yapı: {type(n).__name__}. Sadece sayılar, + - * / // % ** ve parantez.")

    def _ikili(self, n: ast.BinOp) -> Sayi:
        a, b = self(n.left), self(n.right)
        op = n.op
        if isinstance(a, float) or isinstance(b, float):
            self.yaklasik = True
        try:
            if isinstance(op, ast.Add):
                return a + b
            if isinstance(op, ast.Sub):
                return a - b
            if isinstance(op, ast.Mult):
                return a * b
            if isinstance(op, (ast.Div, ast.FloorDiv, ast.Mod)):
                if b == 0:
                    raise HesapHatasi("Sıfıra bölme.")
                if isinstance(op, ast.Div):
                    return a / b
                if isinstance(op, ast.FloorDiv):
                    return Fraction(a // b) if not isinstance(a // b, float) else a // b
                return a % b
            if isinstance(op, ast.Pow):
                return self._us(a, b)
        except OverflowError:
            raise HesapHatasi("Sonuç çok büyük.") from None
        raise HesapHatasi(f"İzin verilmeyen işlem: {type(op).__name__}")

    def _us(self, a: Sayi, b: Sayi) -> Sayi:
        if _tam_mi(b) and isinstance(a, Fraction):
            us = b.numerator
            if abs(us) > AZAMI_US:
                raise HesapHatasi(f"Üs en fazla {AZAMI_US} olabilir.")
            if a == 0 and us < 0:
                raise HesapHatasi("Sıfırın negatif kuvveti tanımsız (sıfıra bölme).")
            tahmini_bit = max(a.numerator.bit_length(), a.denominator.bit_length()) * abs(us)
            if tahmini_bit > AZAMI_BIT:
                raise HesapHatasi("Sonuç çok büyük (yaklaşık 4200 basamaktan fazla).")
            return a**us
        if isinstance(b, Fraction) and b.denominator == 2 and isinstance(a, Fraction) and a >= 0:
            kok = _kok(a)
            if isinstance(kok, Fraction) and abs(b.numerator) <= AZAMI_US:
                return self._us(kok, Fraction(b.numerator))
        if a < 0 and not _tam_mi(b) and not (isinstance(b, float) and b.is_integer()):
            raise HesapHatasi("Negatif sayının kesirli kuvveti gerçel sayı değil.")
        self.yaklasik = True
        if a == 0 and b < 0:
            raise HesapHatasi("Sıfırın negatif kuvveti tanımsız (sıfıra bölme).")
        return _float(a) ** _float(b)


def ifade_hesapla(ifade: str) -> tuple[Sayi, bool, str]:
    """İfadeyi güvenle hesaplar. Döner: (sonuç, yaklaşık_mı, işlenmiş_ifade)."""
    if not isinstance(ifade, str) or not ifade.strip():
        raise HesapHatasi("Boş ifade.")
    if len(ifade) > AZAMI_IFADE:
        raise HesapHatasi(f"İfade çok uzun (en fazla {AZAMI_IFADE} karakter).")
    islenmis = _on_isle(ifade)
    try:
        agac = ast.parse(islenmis, mode="eval")
    except SyntaxError:
        raise HesapHatasi(
            f"İfade anlaşılmadı: '{ifade}'. Python yazımı kullan: 1250*1.18, (3+4)/2, kok(2), 2**10. "
            "Ondalık için nokta kullan; fonksiyon argümanlarını virgülle ayır.") from None
    if sum(1 for _ in ast.walk(agac)) > AZAMI_DUGUM:
        raise HesapHatasi("İfade çok karmaşık.")
    d = _Degerlendirici()
    sonuc = d(agac)
    if isinstance(sonuc, Fraction) and d.yaklasik:
        # Bir ara adım float idiyse sonuç da yaklaşık sayılmalı.
        sonuc = _float(sonuc)
    return sonuc, d.yaklasik or isinstance(sonuc, float), islenmis


# ---------------------------------------------------------------- araç: hesapla


def hesapla(ayarlar: Ayarlar, ifade: str, basamak: int = VARSAYILAN_BASAMAK) -> dict:
    sonuc, _, islenmis = ifade_hesapla(ifade)
    cikti = {"ifade": ifade}
    if islenmis != ifade.strip():
        cikti["yorumlanan"] = islenmis
    cikti.update(sonuc_bicimle(sonuc, basamak))
    return cikti


# ---------------------------------------------------------------- araç: birim_cevir

F = Fraction

# kategori -> {birim: temel birime çarpan}
_BIRIMLER: dict[str, dict[str, Fraction]] = {
    "uzunluk": {  # metre
        "mm": F(1, 1000), "cm": F(1, 100), "dm": F(1, 10), "m": F(1), "km": F(1000),
        "inc": F("0.0254"), "ft": F("0.3048"), "yarda": F("0.9144"), "mil": F("1609.344"), "denizmili": F(1852),
    },
    "alan": {  # metrekare
        "mm2": F(1, 10**6), "cm2": F(1, 10**4), "m2": F(1), "km2": F(10**6), "ar": F(100),
        "donum": F(1000), "hektar": F(10000), "ft2": F("0.09290304"), "inc2": F("0.00064516"),
        "akre": F("4046.8564224"),
    },
    "hacim": {  # litre
        "ml": F(1, 1000), "cl": F(1, 100), "dl": F(1, 10), "l": F(1), "m3": F(1000), "cm3": F(1, 1000),
        "dm3": F(1), "galon": F("3.785411784"),
    },
    "kutle": {  # gram
        "mg": F(1, 1000), "g": F(1), "kg": F(1000), "ton": F(10**6), "libre": F("453.59237"),
        "ons": F("28.349523125"),
    },
    "zaman": {  # saniye
        "ms": F(1, 1000), "sn": F(1), "dk": F(60), "saat": F(3600), "gun": F(86400), "hafta": F(604800),
    },
    "hiz": {  # m/s
        "m/s": F(1), "km/sa": F(1000, 3600), "mil/sa": F("1609.344") / 3600, "knot": F(1852, 3600),
    },
    "veri": {  # bayt; Windows gibi 1 KB = 1024 bayt
        "bit": F(1, 8), "bayt": F(1), "kb": F(1024), "mb": F(1024**2), "gb": F(1024**3), "tb": F(1024**4),
    },
    "enerji": {  # joule
        "j": F(1), "kj": F(1000), "cal": F("4.184"), "kcal": F(4184), "wh": F(3600), "kwh": F(3600000),
    },
}

_EK_ADLAR: dict[str, str] = {
    # uzunluk
    "milimetre": "mm", "santimetre": "cm", "santim": "cm", "desimetre": "dm", "metre": "m", "kilometre": "km",
    "inç": "inc", "inch": "inc", "in": "inc", "ayak": "ft", "feet": "ft", "foot": "ft", "fit": "ft",
    "yd": "yarda", "yard": "yarda", "mile": "mil", "nmi": "denizmili", "deniz mili": "denizmili",
    # alan
    "metrekare": "m2", "santimetrekare": "cm2", "milimetrekare": "mm2", "kilometrekare": "km2",
    "dönüm": "donum", "dekar": "donum", "da": "donum", "ha": "hektar", "acre": "akre", "sqft": "ft2",
    # hacim
    "litre": "l", "lt": "l", "mililitre": "ml", "metreküp": "m3", "metrekup": "m3", "cc": "cm3",
    "santimetreküp": "cm3", "gal": "galon", "gallon": "galon",
    # kütle
    "gram": "g", "gr": "g", "kilogram": "kg", "kilo": "kg", "miligram": "mg", "t": "ton",
    "lb": "libre", "lbs": "libre", "pound": "libre", "oz": "ons", "ounce": "ons",
    # zaman
    "milisaniye": "ms", "s": "sn", "saniye": "sn", "sec": "sn", "dakika": "dk", "min": "dk",
    "sa": "saat", "h": "saat", "gün": "gun", "day": "gun", "week": "hafta",
    # hız
    "km/saat": "km/sa", "km/h": "km/sa", "kmh": "km/sa", "km/s": "km/sa", "mph": "mil/sa", "kn": "knot",
    "deniz mili/sa": "knot", "denizmili/sa": "knot", "m/sn": "m/s",
    # veri
    "byte": "bayt", "b": "bayt", "kilobayt": "kb", "megabayt": "mb", "gigabayt": "gb", "terabayt": "tb",
    "kib": "kb", "mib": "mb", "gib": "gb", "tib": "tb",
    # enerji
    "joule": "j", "kilojoule": "kj", "kalori": "kcal", "kal": "cal", "kilokalori": "kcal",
}

_SICAKLIK = {"c": "c", "°c": "c", "santigrat": "c", "celsius": "c", "derece": "c",
             "f": "f", "°f": "f", "fahrenhayt": "f", "fahrenheit": "f",
             "k": "k", "kelvin": "k"}

_UYARILAR = {
    "donum": "Dönüm = 1000 m² (yasal dönüm/dekar). Eski 'Osmanlı dönümü' yaklaşık 919 m²'dir.",
    "galon": "Galon = ABD galonu (3,785 L). İngiliz galonu 4,546 L'dir.",
    "kcal": "Besinlerdeki 'kalori' aslında kilokaloridir (kcal).",
}


def _birim_ad(ham: str) -> str:
    s = ham.strip().replace("İ", "i").replace("I", "ı").lower()
    s = s.replace("²", "2").replace("³", "3").replace("^2", "2").replace("^3", "3")
    if s in _EK_ADLAR or s in _SICAKLIK:
        return s
    s2 = re.sub(r"\s+", "", s)
    return s2


def _birim_bul(ham: str) -> tuple[str, str]:
    """-> (kategori, kanonik birim). Sıcaklık için ('sicaklik', 'c'|'f'|'k')."""
    s = _birim_ad(ham)
    if s in _SICAKLIK:
        return "sicaklik", _SICAKLIK[s]
    s = _EK_ADLAR.get(s, s)
    s = _EK_ADLAR.get(s.replace(" ", ""), s)
    for kategori, tablo in _BIRIMLER.items():
        if s in tablo:
            return kategori, s
    tum = sorted({b for t in _BIRIMLER.values() for b in t} | {"c", "f", "k"})
    raise HesapHatasi(f"Bilinmeyen birim: '{ham}'. Bilinen birimler: {', '.join(tum)}")


def _sicaklik_cevir(x: Fraction, kaynak: str, hedef: str) -> Fraction:
    if kaynak == "f":
        c = (x - 32) * F(5, 9)
    elif kaynak == "k":
        c = x - F("273.15")
    else:
        c = x
    if c < F("-273.15"):
        raise HesapHatasi("Mutlak sıfırın (-273,15 °C) altında sıcaklık olmaz.")
    if hedef == "f":
        return c * F(9, 5) + 32
    if hedef == "k":
        return c + F("273.15")
    return c


def birim_cevir(ayarlar: Ayarlar, deger: float, kaynak: str, hedef: str,
                basamak: int = VARSAYILAN_BASAMAK) -> dict:
    x = _kesire(deger)
    k1, b1 = _birim_bul(kaynak)
    k2, b2 = _birim_bul(hedef)
    if k1 != k2:
        raise HesapHatasi(f"'{kaynak}' ({k1}) '{hedef}' ({k2}) birimine çevrilemez; türleri farklı.")
    if k1 == "sicaklik":
        sonuc = _sicaklik_cevir(x, b1, b2)
    else:
        sonuc = x * _BIRIMLER[k1][b1] / _BIRIMLER[k1][b2]
    cikti = {"deger": deger, "kaynak": b1, "hedef": b2, "tur": k1}
    cikti.update(sonuc_bicimle(sonuc, basamak))
    uyarilar = [_UYARILAR[b] for b in (b1, b2) if b in _UYARILAR]
    if "km/s" in (_birim_ad(kaynak), _birim_ad(hedef)):
        uyarilar.append("km/s, km/saat olarak yorumlandı (km/saniye değil).")
    if k1 == "veri":
        uyarilar.append("1 KB = 1024 bayt alındı (Windows'un gösterdiği gibi). Disk üreticileri 1000 kullanır.")
    if uyarilar:
        cikti["uyari"] = " ".join(dict.fromkeys(uyarilar))
    return cikti


# ---------------------------------------------------------------- araç: geometri

SEKILLER = ("kare", "dikdortgen", "ucgen", "daire", "yamuk", "paralelkenar",
            "kup", "dikdortgen_prizma", "silindir", "kure", "koni", "piramit")


def _olcu(olculer: dict, *adlar: str, zorunlu: bool = True) -> Fraction | None:
    for ad in adlar:
        if olculer.get(ad) is not None:
            x = _kesire(olculer[ad])
            if x <= 0:
                raise HesapHatasi(f"'{ad}' pozitif olmalı.")
            return x
    if zorunlu:
        # Araç açıklaması kısa (bağlam tasarrufu); hangi ölçünün gerektiğini hata söyler.
        raise HesapHatasi("Eksik ölçü: " + " ya da ".join(f"'{a}'" for a in adlar) + ".")
    return None


def _pi_carp(x: Fraction) -> float:
    return math.pi * _float(x)


def geometri(ayarlar: Ayarlar, sekil: str, kenar: float | None = None, en: float | None = None,
             boy: float | None = None, yukseklik: float | None = None, yaricap: float | None = None,
             cap: float | None = None, a: float | None = None, b: float | None = None, c: float | None = None,
             birim: str = "", basamak: int = VARSAYILAN_BASAMAK) -> dict:
    o = {"kenar": kenar, "en": en, "boy": boy, "yukseklik": yukseklik, "yaricap": yaricap, "cap": cap,
         "a": a, "b": b, "c": c}
    u = birim.strip()
    u2, u3 = (f" {u}²", f" {u}³") if u else ("", "")
    sonuc: dict[str, Any] = {"sekil": sekil}
    olcumler: dict[str, tuple[Sayi, str]] = {}

    def r_al() -> Fraction:
        r = _olcu(o, "yaricap", zorunlu=False)
        if r is None:
            r = _olcu(o, "cap") / 2
        return r

    if sekil == "kare":
        k = _olcu(o, "kenar", "a")
        olcumler = {"alan": (k * k, "kenar²"), "cevre": (4 * k, "4 × kenar")}
    elif sekil == "dikdortgen":
        e, bb = _olcu(o, "en", "a"), _olcu(o, "boy", "b")
        olcumler = {"alan": (e * bb, "en × boy"), "cevre": (2 * (e + bb), "2 × (en + boy)"),
                    "kosegen": (_kok(e * e + bb * bb), "√(en² + boy²)")}
    elif sekil == "ucgen":
        if o["a"] is not None and o["b"] is not None and o["c"] is not None:
            x, y, z = _olcu(o, "a"), _olcu(o, "b"), _olcu(o, "c")
            if x + y <= z or x + z <= y or y + z <= x:
                raise HesapHatasi("Bu kenarlarla üçgen olmaz (iki kenarın toplamı üçüncüden büyük olmalı).")
            s = (x + y + z) / 2
            olcumler = {"alan": (_kok(s * (s - x) * (s - y) * (s - z)), "Heron: √(s(s−a)(s−b)(s−c))"),
                        "cevre": (x + y + z, "a + b + c")}
        else:
            t, h = _olcu(o, "kenar", "a", "en"), _olcu(o, "yukseklik")
            olcumler = {"alan": (t * h / 2, "taban × yükseklik / 2")}
    elif sekil == "daire":
        r = r_al()
        olcumler = {"alan": (_pi_carp(r * r), "π × r²"), "cevre": (_pi_carp(2 * r), "2 × π × r")}
    elif sekil == "yamuk":
        x, y, h = _olcu(o, "a"), _olcu(o, "b"), _olcu(o, "yukseklik")
        olcumler = {"alan": ((x + y) * h / 2, "(a + b) × yükseklik / 2  (a, b: paralel kenarlar)")}
    elif sekil == "paralelkenar":
        t, h = _olcu(o, "kenar", "a", "en"), _olcu(o, "yukseklik")
        olcumler = {"alan": (t * h, "taban × yükseklik")}
    elif sekil == "kup":
        k = _olcu(o, "kenar", "a")
        olcumler = {"hacim": (k**3, "kenar³"), "yuzey_alani": (6 * k * k, "6 × kenar²")}
    elif sekil == "dikdortgen_prizma":
        e, bb, h = _olcu(o, "en", "a"), _olcu(o, "boy", "b"), _olcu(o, "yukseklik", "c")
        olcumler = {"hacim": (e * bb * h, "en × boy × yükseklik"),
                    "yuzey_alani": (2 * (e * bb + e * h + bb * h), "2 × (eb + eh + bh)")}
    elif sekil == "silindir":
        r, h = r_al(), _olcu(o, "yukseklik")
        olcumler = {"hacim": (_pi_carp(r * r * h), "π × r² × h"),
                    "yuzey_alani": (_pi_carp(2 * r * (r + h)), "2πr(r + h)")}
    elif sekil == "kure":
        r = r_al()
        olcumler = {"hacim": (_pi_carp(F(4, 3) * r**3), "4/3 × π × r³"),
                    "yuzey_alani": (_pi_carp(4 * r * r), "4 × π × r²")}
    elif sekil == "koni":
        r, h = r_al(), _olcu(o, "yukseklik")
        ana = _kok(r * r + h * h)
        olcumler = {"hacim": (_pi_carp(r * r * h / 3), "π × r² × h / 3"),
                    "yuzey_alani": (math.pi * _float(r) * (_float(r) + _float(ana)), "πr(r + √(r² + h²))")}
    elif sekil == "piramit":
        e = _olcu(o, "en", "kenar", "a")
        bb = _olcu(o, "boy", "b", zorunlu=False) or e
        h = _olcu(o, "yukseklik")
        olcumler = {"hacim": (e * bb * h / 3, "taban alanı × yükseklik / 3  (dikdörtgen taban)")}
    else:
        raise HesapHatasi(f"Bilinmeyen şekil: '{sekil}'. Şunlardan biri: {', '.join(SEKILLER)}")

    for ad, (deger, formul) in olcumler.items():
        b = sonuc_bicimle(deger, basamak)
        ek = u3 if ad == "hacim" else (u2 if ad in ("alan", "yuzey_alani") else (f" {u}" if u else ""))
        sonuc[ad] = {"sayi": b["sayi"], "metin": b["metin"] + ek, "formul": formul, "kesin": b["kesin"]}
    return sonuc


# ---------------------------------------------------------------- araç: yuzde_hesapla

YUZDE_ISLEMLERI = ("yuzdesi", "oran", "degisim", "ekle", "indir", "dahilden_haric")


def yuzde_hesapla(ayarlar: Ayarlar, islem: str, a: float, b: float, basamak: int = VARSAYILAN_BASAMAK) -> dict:
    x, y = _kesire(a), _kesire(b)
    a, b = sonuc_bicimle(x)["metin"], sonuc_bicimle(y)["metin"]  # açıklamada '18.0' yerine '18'
    ek: dict[str, Any] = {}
    if islem == "yuzdesi":
        sonuc, aciklama = x * y / 100, f"{a} sayısının %{b}'si"
    elif islem == "oran":
        if y == 0:
            raise HesapHatasi("Sıfıra bölme: b sıfır olamaz.")
        sonuc, aciklama = x / y * 100, f"{a}, {b} sayısının yüzde kaçı"
    elif islem == "degisim":
        if x == 0:
            raise HesapHatasi("Eski değer 0 iken yüzde değişim tanımsız.")
        sonuc, aciklama = (y - x) / abs(x) * 100, f"{a} → {b} yüzde değişim (+ artış, − azalış)"
    elif islem == "ekle":
        sonuc, aciklama = x * (1 + y / 100), f"{a} + %{b} (zam/KDV dahil)"
        ek["eklenen"] = sonuc_bicimle(x * y / 100, basamak)
    elif islem == "indir":
        sonuc, aciklama = x * (1 - y / 100), f"{a} − %{b} (indirim)"
        ek["indirim"] = sonuc_bicimle(x * y / 100, basamak)
    elif islem == "dahilden_haric":
        if y <= -100:
            raise HesapHatasi("Oran -100'den büyük olmalı.")
        sonuc, aciklama = x / (1 + y / 100), f"%{b} dahil {a} tutarının vergisiz/hariç hâli"
        ek["vergi_tutari"] = sonuc_bicimle(x - sonuc, basamak)
    else:
        raise HesapHatasi(f"Bilinmeyen işlem: '{islem}'. Şunlardan biri: {', '.join(YUZDE_ISLEMLERI)}")
    cikti = {"islem": islem, "aciklama": aciklama}
    cikti.update(sonuc_bicimle(sonuc, basamak))
    if islem in ("ekle", "indir", "dahilden_haric"):
        cikti["kurus_yuvarlamali"] = sonuc_bicimle(_yuvarla(sonuc, F(2)), 2)["metin"]
    cikti.update(ek)
    return cikti


# ---------------------------------------------------------------- araç: tarih_hesapla

_GUN_ADLARI = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")


def _tarih(metin: str) -> date:
    from .notlar import tarih_coz  # döngüsel içe aktarmayı önlemek için burada
    try:
        return tarih_coz(metin)
    except ValueError as e:
        raise HesapHatasi(str(e)) from None


def _tatil_satiri(t: dict) -> str:
    g = t["tarih"]
    ek = " (yarım gün)" if t["tur"] == "yarim" else ""
    return f"{g.strftime('%d.%m.%Y')} {_GUN_ADLARI[g.weekday()]}: {t['ad']}{ek}"


_EN_COK_LISTE = 30


def tarih_hesapla(ayarlar: Ayarlar, islem: str, baslangic: str = "bugün", bitis: str | None = None,
                  gun: int | None = None) -> dict:
    from . import tatiller as T

    ek = tuple(getattr(ayarlar, "ek_tatiller", ()) or ())
    bas = _tarih(baslangic)
    if islem == "fark":
        if not bitis:
            raise HesapHatasi("'fark' için bitis tarihi gerekli.")
        bit = _tarih(bitis)
        fark = (bit - bas).days
        kucuk, buyuk = (bas, bit) if fark >= 0 else (bit, bas)
        if (buyuk - kucuk).days > 366 * 50:
            raise HesapHatasi("İş günü hesabı en fazla 50 yıllık aralık için yapılır.")
        hafta, artan = divmod(abs(fark), 7)
        s = T.is_gunu_say(kucuk, buyuk, ek)
        cikti = {"islem": "fark", "baslangic": bas.isoformat(), "bitis": bit.isoformat(), "gun_farki": fark,
                 "hafta_gun": f"{hafta} hafta {artan} gün",
                 "is_gunu": s["is_gunu"], "pzt_cuma_gunu": s["pzt_cuma"],
                 "dusulen_tatiller": [_tatil_satiri(t) for t in s["tam"][:_EN_COK_LISTE]],
                 "not": "gun_farki bitiş − başlangıç (başlangıç günü sayılmaz). İş günü: başlangıç dahil bitiş "
                        "hariç, Pazartesi-Cuma, hafta içine düşen resmi tatiller düşüldü; arife (yarım gün) iş "
                        "günü sayıldı. İdari izinler dahil değil."}
        if len(s["tam"]) > _EN_COK_LISTE:
            cikti["dusulen_tatil_sayisi"] = len(s["tam"])
        if s["yarim"]:
            cikti["yarim_gunler"] = [_tatil_satiri(t) for t in s["yarim"][:_EN_COK_LISTE]]
        if s["uyarilar"]:
            cikti["uyarilar"] = s["uyarilar"]
        return cikti
    if islem == "ekle":
        if gun is None:
            raise HesapHatasi("'ekle' için gun gerekli (geri gitmek için negatif).")
        if abs(gun) > 365 * 200:
            raise HesapHatasi("En fazla 200 yıllık gün eklenebilir.")
        try:
            sonuc = bas + timedelta(days=gun)
        except OverflowError:
            raise HesapHatasi("Tarih aralık dışında.") from None
        cikti = {"islem": "ekle", "baslangic": bas.isoformat(), "gun": gun, "sonuc": sonuc.isoformat(),
                 "sonuc_tr": sonuc.strftime("%d.%m.%Y"), "gun_adi": _GUN_ADLARI[sonuc.weekday()]}
        if not T.is_gunu_mu(sonuc, ek):
            cikti["not"] = "Sonuç iş günü değil (hafta sonu ya da resmi tatil)."
        return cikti
    if islem == "is_gunu_ekle":
        if gun is None:
            raise HesapHatasi("'is_gunu_ekle' için gun gerekli (kaç iş günü; geri için negatif).")
        if abs(gun) > 5000:
            raise HesapHatasi("En fazla 5000 iş günü eklenebilir.")
        try:
            sonuc, atlanan, uyarilar = T.is_gunu_ilerle(bas, gun, ek)
        except OverflowError:
            raise HesapHatasi("Tarih aralık dışında.") from None
        cikti = {"islem": "is_gunu_ekle", "baslangic": bas.isoformat(), "is_gunu": gun,
                 "sonuc": sonuc.isoformat(), "sonuc_tr": sonuc.strftime("%d.%m.%Y"),
                 "gun_adi": _GUN_ADLARI[sonuc.weekday()], "takvim_gunu": (sonuc - bas).days,
                 "atlanan_tatiller": [_tatil_satiri(t) for t in atlanan[:_EN_COK_LISTE]],
                 "not": "Başlangıç günü sayılmaz; hafta sonu ve resmi tatiller atlanır, arife iş günü sayılır."}
        if uyarilar:
            cikti["uyarilar"] = uyarilar
        return cikti
    if islem == "tatiller":
        yil = bas.year
        liste = T.yil_tatilleri(yil, ek)
        tam_hafta_ici = sum(1 for t in liste if t["tur"] == "tam" and t["tarih"].weekday() < 5)
        cikti = {"islem": "tatiller", "yil": yil, "tatiller": [_tatil_satiri(t) for t in liste],
                 "hafta_icine_dusen_tam_gun": tam_hafta_ici,
                 "not": "Yarım gün: 13.00'ten sonra tatil. İdari izinler (köprü) resmi tatil değildir."}
        u = T.yil_uyarisi(yil)
        if u:
            cikti["uyarilar"] = [u]
        return cikti
    raise HesapHatasi("islem 'fark', 'ekle', 'is_gunu_ekle' ya da 'tatiller' olmalı.")


# ---------------------------------------------------------------- kayıt


def _sema(ozellikler: dict, zorunlu: list[str]) -> dict:
    return {"type": "object", "properties": ozellikler, "required": zorunlu}


# Ondalık basamak (varsayılan 10). Bağlam tasarrufu için sadece hesapla'da modele açık; birim/geometri/yüzde
# fonksiyonları basamak'ı hâlâ kabul eder (Python'dan çağrılınca), model sonucu cevapta yuvarlar.
_BASAMAK = {"type": "integer"}


def hesap_araclari() -> list[Arac]:
    sayi = {"type": "number"}
    return [
        Arac("hesapla",
             "İfadeyi KESİN hesaplar; her hesapta kullan. Ondalık nokta. Türkçe fonksiyonlar: kok, yuvarla(x,n), "
             "log, ln, faktoriyel, sin (derece)... pi, e. Yüzde: 1500*%18.",
             hesapla,
             _sema({"ifade": {"type": "string", "description": "örn. (1250+3400)*1.2"},
                    "basamak": _BASAMAK}, ["ifade"])),
        Arac("birim_cevir",
             "Birim çevirir (kesin): uzunluk, alan (m2, dönüm, hektar), hacim, kütle, zaman, hız, veri, enerji, sıcaklık.",
             birim_cevir,
             _sema({"deger": sayi, "kaynak": {"type": "string"}, "hedef": {"type": "string"}},
                   ["deger", "kaynak", "hedef"])),
        Arac("geometri",
             "Alan, çevre, hacim hesaplar. ucgen: kenar+yukseklik ya da a,b,c; yamuk: a,b,yukseklik; daire: yaricap/cap.",
             geometri,
             _sema({"sekil": {"type": "string", "enum": list(SEKILLER)},
                    "kenar": sayi, "en": sayi, "boy": sayi, "yukseklik": sayi, "yaricap": sayi, "cap": sayi,
                    "a": sayi, "b": sayi, "c": sayi,
                    "birim": {"type": "string", "description": "örn. m"}}, ["sekil"])),
        Arac("yuzde_hesapla",
             "Yüzde (kesin). yuzdesi: a'nın %b'si; oran: a, b'nin %kaçı; degisim: a'dan b'ye %; ekle: a'ya %b zam/KDV; "
             "indir: a'dan %b indirim; dahilden_haric: KDV %b dahil a'yı ayır.",
             yuzde_hesapla,
             _sema({"islem": {"type": "string", "enum": list(YUZDE_ISLEMLERI)}, "a": sayi, "b": sayi}, ["islem", "a", "b"])),
        Arac("tarih_hesapla",
             "fark: gün ve iş günü (tatiller düşülür); ekle: gun ekler (eksi: geri); is_gunu_ekle: gun iş günü "
             "ilerler; tatiller: yılın resmi tatilleri.",
             tarih_hesapla,
             _sema({"islem": {"type": "string", "enum": ["fark", "ekle", "is_gunu_ekle", "tatiller"]},
                    "baslangic": {"type": "string"}, "bitis": {"type": "string"},
                    "gun": {"type": "integer"}}, ["islem"])),
    ]
