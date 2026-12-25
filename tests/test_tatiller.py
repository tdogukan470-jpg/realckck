"""Resmi tatiller + iş günü hesabı (asistan/araclar/tatiller.py, tarih_hesapla)."""
from datetime import date
from pathlib import Path

import pytest

from asistan.araclar import hesap as H
from asistan.araclar import tatiller as T
from asistan.config import AyarHatasi, ayarlari_dogrula


def _gunler(yil):
    return {t["tarih"]: t for t in T.yil_tatilleri(yil)}


def test_2027_tatilleri_diyanet_listesiyle_ayni():
    g = _gunler(2027)
    tam = sorted(d for d, t in g.items() if t["tur"] == "tam")
    yarim = sorted(d for d, t in g.items() if t["tur"] == "yarim")
    beklenen_tam = [date(2027, 1, 1), date(2027, 3, 9), date(2027, 3, 10), date(2027, 3, 11),
                    date(2027, 4, 23), date(2027, 5, 1), date(2027, 5, 16), date(2027, 5, 17),
                    date(2027, 5, 18), date(2027, 5, 19), date(2027, 7, 15), date(2027, 8, 30),
                    date(2027, 10, 29)]
    assert tam == beklenen_tam
    assert yarim == [date(2027, 3, 8), date(2027, 5, 15), date(2027, 10, 28)]
    # 19 Mayıs 2027 = Kurban 4. gün + Gençlik ve Spor Bayramı → tek satır, iki ad
    assert "Kurban Bayramı 4. gün" in g[date(2027, 5, 19)]["ad"] and "Gençlik" in g[date(2027, 5, 19)]["ad"]
    assert all(t["kesin"] for t in g.values())


def test_2026_dini_bayramlar():
    g = _gunler(2026)
    assert g[date(2026, 3, 19)]["tur"] == "yarim"
    assert [g[date(2026, 3, d)]["tur"] for d in (20, 21, 22)] == ["tam"] * 3
    assert g[date(2026, 5, 26)]["tur"] == "yarim"
    assert [g[date(2026, 5, d)]["tur"] for d in (27, 28, 29, 30)] == ["tam"] * 4


def test_tahmini_ve_bilinmeyen_yil_uyarisi():
    assert T.yil_uyarisi(2027) is None
    assert "tahmin" in T.yil_uyarisi(2029)
    assert all(not t["kesin"] for t in T.yil_tatilleri(2029) if "Bayramı" in t["ad"] and "Ramazan" in t["ad"])
    assert "tabloda yok" in T.yil_uyarisi(2040)
    # tabloda olmayan yılda sabit tatiller yine var
    assert date(2040, 10, 29) in _gunler(2040)
    # 15 Temmuz 2017'den önce yok
    assert date(2016, 7, 15) not in _gunler(2016) and date(2017, 7, 15) in _gunler(2017)


def test_fark_tatilleri_duser():
    # Mart 2027: 23 Pzt-Cuma; 9-11 Mart (Salı-Perşembe) Ramazan Bayramı → 20 iş günü; 8 Mart arife yarım gün
    t = H.tarih_hesapla(None, "fark", "2027-03-01", "2027-04-01")
    assert t["pzt_cuma_gunu"] == 23 and t["is_gunu"] == 20
    assert len(t["dusulen_tatiller"]) == 3 and t["dusulen_tatiller"][0].startswith("09.03.2027 Salı")
    assert t["yarim_gunler"] == ["08.03.2027 Pazartesi: Ramazan Bayramı arifesi (yarım gün)"]
    assert "uyarilar" not in t
    # 2027 yılının tamamı: 261 Pzt-Cuma − hafta içine düşen 11 tam gün tatil = 250
    # (1 Mayıs Cumartesi ve 16 Mayıs Pazar hafta sonu; 19 Mayıs çakışması tek sayılır)
    t = H.tarih_hesapla(None, "fark", "2027-01-01", "2028-01-01")
    assert t["pzt_cuma_gunu"] == 261 and t["is_gunu"] == 250
    # ters sıra aynı sonuç
    assert H.tarih_hesapla(None, "fark", "2028-01-01", "2027-01-01")["is_gunu"] == 250


def test_fark_eski_senaryo_degismedi():
    # Bitiş günü (1 Ocak) hariç olduğu için yılbaşı düşülmez
    assert H.tarih_hesapla(None, "fark", "2026-12-06", "01.01.2027")["is_gunu"] == 19
    t = H.tarih_hesapla(None, "fark", "2026-12-07", "2026-12-14")
    assert t["is_gunu"] == 5 and t["dusulen_tatiller"] == [] and "yarim_gunler" not in t


def test_fark_uyari_tahmini_yil():
    t = H.tarih_hesapla(None, "fark", "2029-01-01", "2029-12-31")
    assert any("tahmin" in u for u in t["uyarilar"])


def test_fark_cok_uzun_aralik_reddedilir():
    with pytest.raises(H.HesapHatasi, match="50 yıl"):
        H.tarih_hesapla(None, "fark", "1990-01-01", "2090-01-01")


def test_is_gunu_ekle():
    # 5 Mart 2027 Cuma + 3 iş günü: 8 Pzt (arife, iş günü), 9-11 bayram, 12 Cuma, 15 Pzt → 15 Mart
    t = H.tarih_hesapla(None, "is_gunu_ekle", "05.03.2027", gun=3)
    assert t["sonuc"] == "2027-03-15" and t["gun_adi"] == "Pazartesi" and t["takvim_gunu"] == 10
    assert len(t["atlanan_tatiller"]) == 3
    # geri
    t = H.tarih_hesapla(None, "is_gunu_ekle", "2027-03-15", gun=-3)
    assert t["sonuc"] == "2027-03-05"
    # 0 iş günü = kendisi
    assert H.tarih_hesapla(None, "is_gunu_ekle", "2027-03-06", gun=0)["sonuc"] == "2027-03-06"
    # hafta sonundan başlayınca: Cumartesi + 1 = Pazartesi
    assert H.tarih_hesapla(None, "is_gunu_ekle", "2026-12-26", gun=1)["sonuc"] == "2026-12-28"
    # fark ile tutarlı: bas'tan sonuc'a (bas hariç, sonuc dahil) iş günü = gun
    for bas, n in (("2027-01-01", 40), ("2027-05-10", 7), ("2026-10-20", 15)):
        s = H.tarih_hesapla(None, "is_gunu_ekle", bas, gun=n)["sonuc"]
        bas_d, son_d = date.fromisoformat(bas), date.fromisoformat(s)
        bas_is_gunu = 1 if T.is_gunu_mu(bas_d) else 0
        ertesi = date.fromordinal(son_d.toordinal() + 1).isoformat()
        fark = H.tarih_hesapla(None, "fark", bas, ertesi)["is_gunu"]
        assert fark - bas_is_gunu == n, (bas, n, s)


@pytest.mark.parametrize("args,parca", [
    ({"islem": "is_gunu_ekle"}, "gun gerekli"),
    ({"islem": "is_gunu_ekle", "gun": 6000}, "5000"),
])
def test_is_gunu_ekle_hatalar(args, parca):
    with pytest.raises(H.HesapHatasi, match=parca):
        H.tarih_hesapla(None, baslangic="2027-01-01", **args)


def test_ekle_tatil_notu():
    t = H.tarih_hesapla(None, "ekle", "2027-03-01", gun=8)  # 9 Mart, bayram
    assert t["sonuc"] == "2027-03-09" and "iş günü değil" in t["not"]
    assert "not" not in H.tarih_hesapla(None, "ekle", "2027-03-01", gun=11)  # 12 Mart Cuma


def test_tatiller_listesi():
    t = H.tarih_hesapla(None, "tatiller", "2027-06-01")
    assert t["yil"] == 2027 and len(t["tatiller"]) == 16
    assert t["hafta_icine_dusen_tam_gun"] == 11
    assert t["tatiller"][0] == "01.01.2027 Cuma: Yılbaşı"
    assert "uyarilar" not in t
    assert "uyarilar" in H.tarih_hesapla(None, "tatiller", "2035-01-01")


class _A:
    def __init__(self, ek):
        self.ek_tatiller = ek


def test_ek_tatiller_config():
    ek = (date(2027, 3, 12),)  # idari izin varsayalım: Cuma
    t = H.tarih_hesapla(_A(ek), "fark", "2027-03-01", "2027-04-01")
    assert t["is_gunu"] == 19 and any("Ek tatil" in s for s in t["dusulen_tatiller"])
    assert H.tarih_hesapla(_A(ek), "is_gunu_ekle", "05.03.2027", gun=3)["sonuc"] == "2027-03-16"


def _ham(tmp_path, **ek):
    d = {"kok_dizin": str(tmp_path / "A"), "izinli_klasorler": [str(tmp_path / "B")]}
    d.update(ek)
    return d


def test_config_ek_tatiller(tmp_path):
    a = ayarlari_dogrula(_ham(tmp_path, ek_tatiller=["2027-01-02", date(2027, 1, 2), "2026-12-31"]))
    assert a.ek_tatiller == (date(2026, 12, 31), date(2027, 1, 2))
    assert ayarlari_dogrula(_ham(tmp_path)).ek_tatiller == ()
    for kotu in ("2027-01-02", ["02.01.2027"], [5]):
        with pytest.raises(AyarHatasi, match="ek_tatiller"):
            ayarlari_dogrula(_ham(tmp_path, ek_tatiller=kotu))


def test_config_ornek_yaml_gecerli_ve_ek_tatiller_yorumda():
    import yaml
    metin = (Path(__file__).resolve().parents[1] / "config.ornek.yaml").read_text(encoding="utf-8")
    assert "# ek_tatiller: ['2027-01-02']" in metin
    ham = yaml.safe_load(metin)
    assert "ek_tatiller" not in ham
