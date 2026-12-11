"""Hesap araçları testleri (Linux; gerçek modelin bu araçları seçtiği PC'de test edilmedi)."""

import ast
import time
from datetime import date
from pathlib import Path

import pytest

from asistan.ajan import Ajan
from asistan.araclar import AracKaydi, tum_araclar
from asistan.araclar import hesap as H
from asistan.araclar import notlar as N
from asistan.llm import AracCagrisi, MockLLM


def h(ifade, **k):
    return H.hesapla(None, ifade, **k)


# ---------------------------------------------------------------- hesapla: doğruluk


@pytest.mark.parametrize("ifade,sayi", [
    ("0.1+0.2", 0.3), ("1+2*3", 7), ("(1+2)*3", 9), ("2**10", 1024), ("7/2", 3.5), ("7//2", 3),
    ("10 % 3", 1), ("-3**2", -9), ("(-3)**2", 9), ("2**-2", 0.25), ("1500*%18", 270),
    ("1500 * %18", 270), ("%50*80", 40), ("3,5*2", 7), ("1.234,56+0,44", 1235), ("12.345.678+2", 12345680),
    ("2×3÷4", 1.5), ("2^3", 8), ("=SUM", None), ("kok(16)", 4), ("√16", 4), ("kok(2.25)", 1.5),
    ("9**0.5", 3), ("kupkok(-27)", -3), ("mutlak(-4.5)", 4.5), ("yuvarla(2.5)", 3), ("yuvarla(-2.5)", -3),
    ("yuvarla(1.005,2)", 1.01), ("yuvarla(1234.5,-2)", 1200), ("taban(-2.5)", -3), ("tavan(2.1)", 3),
    ("min(4,2,9)", 2), ("max(3,7.5)", 7.5), ("toplam(1,2,3.5)", 6.5), ("ortalama(1,2,3,4)", 2.5),
    ("faktoriyel(5)", 120), ("kombinasyon(5,2)", 10), ("C(5,2)", 10), ("permutasyon(5,2)", 20),
    ("mod(17,5)", 2), ("ebob(12,18)", 6), ("ekok(4,6)", 12), ("1e3", 1000), ("5²", 25), ("(1250+3400)*1.2", 5580),
])
def test_hesapla_degerler(ifade, sayi):
    if sayi is None:
        with pytest.raises(H.HesapHatasi):
            h(ifade)
        return
    assert h(ifade)["sayi"] == sayi


@pytest.mark.parametrize("ifade,beklenen", [
    ("sin(30)", 0.5), ("cos(60)", 0.5), ("cos(90)", 0), ("sin(180)", 0), ("tan(45)", 1), ("asin(1)", 90),
    ("log(1000)", 3), ("log(8,2)", 3), ("ln(e)", 1), ("pi", 3.1415926536), ("kok(2)", 1.4142135624),
    ("exp(0)", 1), ("radyan(180)", 3.1415926536), ("derece(pi)", 180), ("8**(1/3)", 2),
])
def test_hesapla_yaklasik(ifade, beklenen):
    s = h(ifade)
    assert s["sayi"] == pytest.approx(beklenen, abs=1e-9)
    assert s["kesin"] is False and "Yaklaşık" in s["not"]


def test_kesinlik_ve_bicim():
    s = h("0.1+0.2")
    assert s == {"ifade": "0.1+0.2", "sayi": 0.3, "metin": "0,3", "kesin": True}
    s = h("1/3")
    assert s["kesin"] is False and s["kesir"] == "1/3" and s["metin"] == "0,3333333333"
    assert h("1/3", basamak=2)["metin"] == "0,33"
    assert h("2/3", basamak=0)["sayi"] == 1
    assert h("1234567.891")["metin"] == "1.234.567,891"
    assert h("-1234.5")["metin"] == "-1.234,5"
    assert h("0.000001*0")["metin"] == "0"
    assert h("10**25")["metin"] == "10.000.000.000.000.000.000.000.000"


def test_toplu_kesinlik_float_hatasi_yok():
    # Python float'ta 0.1 * 3 = 0.30000000000000004; burada tam 0,3.
    assert h("0.1*3")["sayi"] == 0.3
    assert h("toplam(" + ",".join(["0.1"] * 10) + ")")["sayi"] == 1
    assert h("1.15*100")["sayi"] == 115


def test_cok_buyuk_sonuc_bilimsel():
    s = h("faktoriyel(100)")
    assert s["basamak_sayisi"] == 158 and s["metin"].startswith("9,33262×10^157") and s["sayi"] is None


def test_tarama_bulgulari():
    """Rastgele girdi taramasında (3,1 milyon ifade) kaçan istisnalar."""
    assert h("min(7)")["sayi"] == 7 and h("max(2.5)")["sayi"] == 2.5
    s = h("%18-1e308")
    assert s["basamak_sayisi"] == 308 and s["metin"].startswith("-9,99999×10^307")
    with pytest.raises(H.HesapHatasi, match="çok büyük"):
        h("exp(1e308)")
    assert h("yuvarla(1e308)")["basamak_sayisi"] == 309
    with pytest.raises(H.HesapHatasi, match="çok büyük"):
        h("1e-308**-19")


def test_yorumlanan_ifade_gosterilir():
    assert h("1500*%18")["yorumlanan"] == "1500*(18/100)"
    assert "yorumlanan" not in h("1+1")


# ---------------------------------------------------------------- hesapla: hatalar ve güvenlik


@pytest.mark.parametrize("ifade,parca", [
    ("1/0", "Sıfıra bölme"), ("5//0", "Sıfıra bölme"), ("5%0", "Sıfıra bölme"), ("mod(5,0)", "Sıfıra"),
    ("0**-1", "tanımsız"), ("kok(-4)", "Negatif"), ("(-8)**0.5", "kesirli kuvveti"), ("log(0)", "pozitif"),
    ("ln(-1)", "pozitif"), ("log(5,1)", "tabanı"), ("asin(2)", "-1 ile 1"), ("tan(90)", "tanımsız"),
    ("faktoriyel(2.5)", "tam sayı"), ("faktoriyel(-1)", "Negatif"), ("faktoriyel(5000)", "en fazla"),
    ("x+1", "Bilinmeyen ad"), ("kok", "parantezle"), ("1+", "anlaşılmadı"), ("", "Boş"), ("   ", "Boş"),
    ("kok(1,2)", "argüman"), ("yuvarla(1, 2, 3)", "argüman"), ("min()", "argüman"),
])
def test_hesapla_hata_mesajlari(ifade, parca):
    with pytest.raises(H.HesapHatasi, match=parca):
        h(ifade)


@pytest.mark.parametrize("ifade", [
    "__import__('os').system('echo hack')", "open('x.txt')", "(1).__class__", "().__class__.__bases__",
    "eval('1+1')", "exec('x=1')", "lambda: 1", "[1,2][0]", "{'a':1}", "'abc'", "1 if 1 else 2", "1<2",
    "x := 5", "print(1)", "globals()", "a.b", "True+1", "1j*1", "[x for x in range(9)]", "kok(x=4)",
    "math.sqrt(4)", "getattr(1,'real')", "f'{1}'", "b'a'",
])
def test_guvenlik_tehlikeli_ifadeler_reddedilir(ifade):
    with pytest.raises(H.HesapHatasi):
        h(ifade)


@pytest.mark.parametrize("ifade", ["9**9**9", "10**100000", "2**20001", "faktoriyel(1000)**100",
                                   "(10**5000)*(10**5000)*(10**5000)", "kombinasyon(10**9, 5)"])
def test_buyuk_sayi_saldirisi_hizli_reddedilir(ifade):
    bas = time.perf_counter()
    with pytest.raises(H.HesapHatasi):
        h(ifade)
    assert time.perf_counter() - bas < 1.0


def test_uzun_ve_karmasik_ifade_reddedilir():
    with pytest.raises(H.HesapHatasi, match="uzun"):
        h("1+" * 300 + "1")
    with pytest.raises(H.HesapHatasi, match="karmaşık"):
        h("+".join(["1"] * 200))


def test_modulde_eval_exec_yok():
    agac = ast.parse(Path(H.__file__).read_text(encoding="utf-8"))
    cagrilar = {n.func.id for n in ast.walk(agac) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert not cagrilar & {"eval", "exec", "compile", "__import__", "open"}


# ---------------------------------------------------------------- birim_cevir


@pytest.mark.parametrize("deger,kaynak,hedef,sayi", [
    (3, "dönüm", "m2", 3000), (2.5, "hektar", "dönüm", 25), (1, "km²", "hektar", 100), (5, "km", "m", 5000),
    (12, "inç", "cm", 30.48), (6, "ft", "m", 1.8288), (1, "mil", "km", 1.609344), (1500, "ml", "litre", 1.5),
    (2, "m³", "litre", 2000), (1, "galon", "L", 3.785411784), (2, "ton", "kg", 2000), (1, "libre", "kg", 0.45359237),
    (90, "dakika", "saat", 1.5), (2, "gün", "saat", 48), (1, "hafta", "dk", 10080), (36, "km/sa", "m/s", 10),
    (10, "m/s", "km/h", 36), (1, "GB", "MB", 1024), (512, "KB", "MB", 0.5), (1, "kWh", "kJ", 3600),
    (100, "kcal", "kJ", 418.4), (100, "C", "F", 212), (32, "°F", "°C", 0), (0, "K", "C", -273.15),
    (36.6, "santigrat", "fahrenhayt", 97.88), ("1.250", "m", "km", 1.25), ("3,5", "kg", "g", 3500),
    (1, "İnç", "MM", 25.4),
])
def test_birim_cevir(deger, kaynak, hedef, sayi):
    assert H.birim_cevir(None, deger, kaynak, hedef)["sayi"] == sayi


def test_birim_cevir_kesin_ve_uyarilar():
    s = H.birim_cevir(None, 1, "dönüm", "m2")
    assert s["kesin"] and "1000 m²" in s["uyari"]
    assert "1024" in H.birim_cevir(None, 1, "GB", "MB")["uyari"]
    assert "km/saat" in H.birim_cevir(None, 100, "km/s", "m/s")["uyari"]
    s = H.birim_cevir(None, 100, "km/sa", "m/s")
    assert s["kesir"] == "250/9" and "uyari" not in s


@pytest.mark.parametrize("deger,kaynak,hedef,parca", [
    (1, "kg", "m", "türleri farklı"), (1, "parsek", "m", "Bilinmeyen birim"), (-300, "C", "K", "Mutlak sıfır"),
    (1, "C", "kg", "türleri farklı"), ("abc", "m", "cm", "Sayı anlaşılmadı"),
])
def test_birim_cevir_hatalar(deger, kaynak, hedef, parca):
    with pytest.raises(H.HesapHatasi, match=parca):
        H.birim_cevir(None, deger, kaynak, hedef)


# ---------------------------------------------------------------- geometri


def test_geometri_duz_sekiller():
    g = H.geometri(None, "dikdortgen", en=12.5, boy=8, birim="m")
    assert g["alan"]["sayi"] == 100 and g["alan"]["metin"] == "100 m²" and g["alan"]["kesin"]
    assert g["cevre"]["sayi"] == 41 and g["cevre"]["metin"] == "41 m"
    assert H.geometri(None, "dikdortgen", en=3, boy=4)["kosegen"]["sayi"] == 5
    assert H.geometri(None, "kare", kenar=7)["alan"]["sayi"] == 49
    assert H.geometri(None, "ucgen", a=3, b=4, c=5)["alan"]["sayi"] == 6
    assert H.geometri(None, "ucgen", kenar=10, yukseklik=3)["alan"]["sayi"] == 15
    assert H.geometri(None, "yamuk", a=6, b=4, yukseklik=5)["alan"]["sayi"] == 25
    assert H.geometri(None, "paralelkenar", kenar=6, yukseklik=2.5)["alan"]["sayi"] == 15
    d = H.geometri(None, "daire", cap=10)
    assert d["alan"]["sayi"] == pytest.approx(78.5398163397) and d["alan"]["kesin"] is False
    assert H.geometri(None, "daire", yaricap=5)["alan"]["sayi"] == d["alan"]["sayi"]


def test_geometri_cisimler():
    assert H.geometri(None, "kup", kenar=3)["hacim"]["sayi"] == 27
    p = H.geometri(None, "dikdortgen_prizma", en=2, boy=3, yukseklik=4, birim="cm")
    assert p["hacim"]["metin"] == "24 cm³" and p["yuzey_alani"]["sayi"] == 52
    assert H.geometri(None, "silindir", yaricap=1, yukseklik=2)["hacim"]["sayi"] == pytest.approx(6.2831853072)
    assert H.geometri(None, "kure", yaricap=3)["hacim"]["sayi"] == pytest.approx(113.0973355292)
    assert H.geometri(None, "koni", yaricap=3, yukseklik=4)["yuzey_alani"]["sayi"] == pytest.approx(75.3982236862)
    assert H.geometri(None, "piramit", en=3, yukseklik=4)["hacim"]["sayi"] == 12


@pytest.mark.parametrize("args,parca", [
    ({"sekil": "kare"}, "Eksik ölçü"), ({"sekil": "kare", "kenar": -2}, "pozitif"),
    ({"sekil": "ucgen", "a": 1, "b": 2, "c": 10}, "üçgen olmaz"), ({"sekil": "altigen", "kenar": 2}, "Bilinmeyen şekil"),
    ({"sekil": "daire"}, "Eksik ölçü"),
])
def test_geometri_hatalar(args, parca):
    with pytest.raises(H.HesapHatasi, match=parca):
        H.geometri(None, **args)


# ---------------------------------------------------------------- yuzde_hesapla


def test_yuzde_islemleri():
    y = H.yuzde_hesapla
    assert y(None, "yuzdesi", 1500, 18)["sayi"] == 270
    assert y(None, "oran", 45, 180)["sayi"] == 25
    assert y(None, "degisim", 80, 100)["sayi"] == 25
    assert y(None, "degisim", 100, 80)["sayi"] == -20
    e = y(None, "ekle", 1000, 20)
    assert e["sayi"] == 1200 and e["eklenen"]["sayi"] == 200 and e["kurus_yuvarlamali"] == "1.200"
    i = y(None, "indir", 250, 15)
    assert i["sayi"] == 212.5 and i["indirim"]["sayi"] == 37.5
    d = y(None, "dahilden_haric", 1180, 20)
    assert d["kurus_yuvarlamali"] == "983,33" and d["vergi_tutari"]["sayi"] == pytest.approx(196.6666666667)
    assert y(None, "dahilden_haric", 1200, 20)["sayi"] == 1000
    assert "%18" in y(None, "yuzdesi", 1500.0, 18.0)["aciklama"]  # '18.0' değil


@pytest.mark.parametrize("islem,a,b,parca", [
    ("oran", 5, 0, "Sıfıra"), ("degisim", 0, 5, "tanımsız"), ("carp", 1, 2, "Bilinmeyen işlem"),
    ("dahilden_haric", 100, -100, "-100"),
])
def test_yuzde_hatalar(islem, a, b, parca):
    with pytest.raises(H.HesapHatasi, match=parca):
        H.yuzde_hesapla(None, islem, a, b)


# ---------------------------------------------------------------- tarih_hesapla


def test_tarih_fark_ve_is_gunu():
    t = H.tarih_hesapla(None, "fark", "2026-12-06", "01.01.2027")
    assert t["gun_farki"] == 26 and t["hafta_gun"] == "3 hafta 5 gün" and t["is_gunu"] == 19
    t = H.tarih_hesapla(None, "fark", "2027-01-01", "2026-12-06")
    assert t["gun_farki"] == -26 and t["is_gunu"] == 19
    # Pazartesi → sonraki Pazartesi: 5 iş günü
    assert H.tarih_hesapla(None, "fark", "2026-12-07", "2026-12-14")["is_gunu"] == 5
    # artık yıl
    assert H.tarih_hesapla(None, "fark", "2028-02-28", "2028-03-01")["gun_farki"] == 2


def test_tarih_ekle(monkeypatch):
    monkeypatch.setattr(N, "_simdi", lambda: __import__("datetime").datetime(2026, 12, 11, 9, 0))
    t = H.tarih_hesapla(None, "ekle", "bugün", gun=21)
    assert t["sonuc"] == "2027-01-01" and t["sonuc_tr"] == "01.01.2027" and t["gun_adi"] == "Cuma"
    assert H.tarih_hesapla(None, "ekle", "01.03.2026", gun=-1)["sonuc"] == "2026-02-28"
    # bugünün tarihi doğru alınmış mı
    assert H.tarih_hesapla(None, "fark", "bugün", "2026-12-31")["gun_farki"] == 20


@pytest.mark.parametrize("args,parca", [
    ({"islem": "fark"}, "bitis"), ({"islem": "ekle"}, "gun gerekli"), ({"islem": "carp"}, "fark"),
    ({"islem": "fark", "baslangic": "geçen salı", "bitis": "bugün"}, "anlaşılmadı"),
    ({"islem": "ekle", "gun": 10**9}, "200 yıl"),
])
def test_tarih_hatalar(args, parca):
    with pytest.raises(H.HesapHatasi, match=parca):
        H.tarih_hesapla(None, **args)


# ---------------------------------------------------------------- kayıt ve döngü


def test_araclar_kayitli_degistirmez():
    kayit = AracKaydi(tum_araclar())
    for ad in ("hesapla", "birim_cevir", "geometri", "yuzde_hesapla", "tarih_hesapla"):
        assert ad in kayit and not kayit.al(ad).degistirir
        tanim = kayit.al(ad).ollama_tanimi()
        assert tanim["function"]["parameters"]["type"] == "object"


def test_sema_metin_sayiyi_duzeltir():
    arac = AracKaydi(tum_araclar()).al("birim_cevir")
    assert arac.dogrula({"deger": "3,5", "kaynak": "kg", "hedef": "g"})["deger"] == 3.5


def test_dongu_hesap_modelden_ve_hata_duzeltme(ortam):
    """MockLLM: model önce hatalı ifade yollar, hata mesajını alıp düzeltir."""
    llm = MockLLM([
        [AracCagrisi("hesapla", {"ifade": "1250 x 12"})],
        [AracCagrisi("hesapla", {"ifade": "1250*12"})],
        [AracCagrisi("yuzde_hesapla", {"islem": "ekle", "a": "15000", "b": "20"})],
        "Yıllık 15.000 TL, KDV dahil 18.000 TL.",
    ])
    sonuc = Ajan(llm, AracKaydi(tum_araclar()), ortam["ayarlar"]).calistir("Aylık 1250'den yıllık ne eder, KDV'li?")
    basari = [c.basarili for c in sonuc.arac_cagrilari]
    assert basari == [False, True, True]
    assert "anlaşılmadı" in sonuc.arac_cagrilari[0].hata
    assert sonuc.arac_cagrilari[1].sonuc["sayi"] == 15000
    assert sonuc.arac_cagrilari[2].sonuc["sayi"] == 18000
    assert sonuc.cevap.startswith("Yıllık")
