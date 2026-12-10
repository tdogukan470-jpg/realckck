"""Not/günlük araçları testleri (Linux'ta; Windows PC'de ve gerçek modelle test edilmedi)."""

import ast
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest

from asistan.ajan import Ajan
from asistan.araclar import AracKaydi, tum_araclar
from asistan.araclar import notlar as N
from asistan.guvenlik import IzinHatasi
from asistan.islem_log import islem_kaydet, islemleri_oku
from asistan.llm import AracCagrisi, MockLLM


class Saat:
    def __init__(self, t: datetime):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def saat(monkeypatch):
    s = Saat(datetime(2026, 12, 9, 14, 30, 0))  # Çarşamba
    monkeypatch.setattr(N, "_simdi", s)
    # İşlem logu da aynı sahte saati kullanmalı; yoksa test gerçek tarihe bağlı olur (2026-12-10'da düştü).
    from asistan import islem_log
    monkeypatch.setattr(islem_log, "_simdi", s)
    return s


@pytest.fixture
def ay(ortam, saat):
    return ortam["ayarlar"]


# ---------------------------------------------------------------- tarih


@pytest.mark.parametrize("metin,beklenen", [
    ("", date(2026, 12, 9)), ("bugün", date(2026, 12, 9)), ("Bugun", date(2026, 12, 9)),
    ("dün", date(2026, 12, 8)), ("yarın", date(2026, 12, 10)),
    ("2026-11-30", date(2026, 11, 30)), ("01.12.2026", date(2026, 12, 1)),
    ("1/12/2026", date(2026, 12, 1)), ("05-12-2026", date(2026, 12, 5)),
])
def test_tarih_coz(saat, metin, beklenen):
    assert N.tarih_coz(metin) == beklenen


def test_tarih_coz_hatali(saat):
    with pytest.raises(ValueError, match="Tarih anlaşılmadı"):
        N.tarih_coz("geçen salı")


# ---------------------------------------------------------------- ekle / ara


def test_not_ekle_ve_db_konumu(ay):
    s = N.not_ekle(ay, "Tapu müdürlüğüne evrak götür #iş", baslik="Tapu", etiketler="Acil, iş")
    assert s["id"] == 1 and s["tarih"] == "2026-12-09"
    assert s["etiketler"] == ["acil", "iş"]  # tekrar eden #iş atıldı
    assert N.db_yolu(ay) == ay.kok_dizin / "veri" / "notlar.db"
    assert N.db_yolu(ay).is_file()
    log = islemleri_oku(ay)
    assert log[-1]["islem"] == "not_ekle" and log[-1]["not_id"] == 1


def test_not_ekle_bos_ve_uzun_reddedilir(ay):
    with pytest.raises(ValueError, match="boş"):
        N.not_ekle(ay, "   ")
    with pytest.raises(ValueError, match="çok uzun"):
        N.not_ekle(ay, "a" * (N.AZAMI_NOT_METNI + 1))
    with pytest.raises(ValueError, match="tur"):
        N.not_ekle(ay, "x", tur="hatirlatma")


def test_turkce_karakter_duyarsiz_arama(ay):
    N.not_ekle(ay, "Öğretmenle görüşme ŞUBAT ayında")
    N.not_ekle(ay, "Market: süt, ekmek")
    assert N.notlari_ara(ay, "ogretmen subat")["bulunan"] == 1
    assert N.notlari_ara(ay, "ÖĞRETMEN")["bulunan"] == 1
    assert N.notlari_ara(ay, "ogretmen ekmek")["bulunan"] == 0  # bütün kelimeler geçmeli
    assert N.notlari_ara(ay)["bulunan"] == 2  # boş sorgu = hepsi


def test_like_ozel_karakterleri_kacislanir(ay):
    N.not_ekle(ay, "indirim %50")
    N.not_ekle(ay, "dosya_adi.txt")
    N.not_ekle(ay, "baska bir sey")
    assert N.notlari_ara(ay, "%")["bulunan"] == 1
    assert N.notlari_ara(ay, "_")["bulunan"] == 1


def test_etiket_tur_ve_tarih_suzgeci(ay, saat):
    N.not_ekle(ay, "Proje toplantısı", etiketler="İş")
    N.not_ekle(ay, "Bugün yorgundum", tur="gunluk")
    N.not_ekle(ay, "Eski not", tarih="2026-11-20", etiketler="is")
    assert N.notlari_ara(ay, etiket="#is")["bulunan"] == 2  # 'İş' ve 'is' aynı sayılır
    assert N.notlari_ara(ay, tur="gunluk")["notlar"][0]["metin"] == "Bugün yorgundum"
    assert N.notlari_ara(ay, baslangic="2026-12-01")["bulunan"] == 2
    assert N.notlari_ara(ay, bitis="30.11.2026")["bulunan"] == 1
    # sıralama: yeni tarih önce
    assert N.notlari_ara(ay)["notlar"][-1]["metin"] == "Eski not"


def test_arama_sonucu_kisaltilir_ve_sinirlanir(ay):
    for i in range(30):
        N.not_ekle(ay, f"not {i} " + "x" * 800)
    s = N.notlari_ara(ay, azami=5)
    assert s["bulunan"] == 30 and s["gosterilen"] == 5
    assert s["notlar"][0]["kisaltildi"] and len(s["notlar"][0]["metin"]) <= 501


# ---------------------------------------------------------------- güncelle / arşiv


def test_guncelle_yedek_alir(ay):
    i = N.not_ekle(ay, "ilk hâl")["id"]
    N.not_guncelle(ay, i, metin="ikinci satır", ekle=True)
    s = N.not_guncelle(ay, i, metin="tamamen yeni #yeni", baslik="Başlık")
    assert s["not"]["metin"] == "tamamen yeni #yeni" and s["not"]["etiketler"] == ["yeni"]
    with sqlite3.connect(N.db_yolu(ay)) as b:
        gecmis = [r[0] for r in b.execute("SELECT metin FROM not_gecmisi WHERE not_id=? ORDER BY id", (i,))]
    b.close()
    assert gecmis == ["ilk hâl", "ilk hâl\nikinci satır"]
    assert N.notlari_ara(ay, "ilk")["bulunan"] == 0 and N.notlari_ara(ay, "yeni")["bulunan"] == 1


def test_guncelle_hatalari(ay):
    with pytest.raises(ValueError, match="numaralı not yok"):
        N.not_guncelle(ay, 99, metin="x")
    i = N.not_ekle(ay, "a")["id"]
    with pytest.raises(ValueError, match="Değiştirilecek"):
        N.not_guncelle(ay, i)


def test_arsiv_silmez_geri_alinir(ay):
    i = N.not_ekle(ay, "gizlenecek not")["id"]
    N.not_arsivle(ay, i)
    assert N.notlari_ara(ay, "gizlenecek")["bulunan"] == 0
    assert N.notlari_ara(ay, "gizlenecek", arsiv_dahil=True)["notlar"][0]["arsiv"] is True
    N.not_arsivle(ay, i, geri_al=True)
    assert N.notlari_ara(ay, "gizlenecek")["bulunan"] == 1


def test_modulde_silme_yok():
    agac = ast.parse(Path(N.__file__).read_text(encoding="utf-8"))
    yasak = {"remove", "unlink", "rmtree", "rmdir"}
    for d in ast.walk(agac):
        if isinstance(d, ast.Attribute):
            assert d.attr not in yasak, d.attr
        if isinstance(d, ast.Constant) and isinstance(d.value, str):
            assert "DELETE FROM" not in d.value.upper() and "DROP TABLE" not in d.value.upper()


# ---------------------------------------------------------------- özetler


def test_gunluk_ozet(ay, saat):
    N.not_ekle(ay, "Sabah koşu #spor", tur="gunluk")
    N.not_ekle(ay, "Rapor bitti #iş")
    N.not_ekle(ay, "Dünkü not", tarih="dün")
    islem_kaydet(ay, "dosya_tasi", kaynak="a", hedef="b")
    s = N.gunluk_ozet(ay)
    assert s["tarih"] == "2026-12-09" and s["gun"] == "9 Aralık 2026 Çarşamba"
    assert (s["not_sayisi"], s["gunluk_sayisi"]) == (1, 1)
    assert s["etiketler"] == {"spor": 1, "iş": 1}
    assert s["asistan_islemleri"]["dosya_tasi"] == 1 and s["asistan_islemleri"]["not_ekle"] == 3
    assert [n["metin"] for n in s["notlar"]] == ["Sabah koşu #spor", "Rapor bitti #iş"]
    dun = N.gunluk_ozet(ay, "dün")
    assert dun["not_sayisi"] == 1 and dun["asistan_islemleri"] == {}  # loglar bugüne ait


def test_gunluk_ozet_bos_gun(ay):
    s = N.gunluk_ozet(ay, "2026-01-01")
    assert s["notlar"] == [] and "uydurma" in s["talimat"]


def test_ozet_metin_siniri(ay):
    for _ in range(5):
        N.not_ekle(ay, "y" * 5000)
    s = N.gunluk_ozet(ay)
    assert sum(len(n["metin"]) for n in s["notlar"]) <= N.OZET_KARAKTER_SINIRI + 5
    assert "uyari" in s


def test_haftalik_ozet(ay, saat):
    N.not_ekle(ay, "Pazartesi işi", tarih="2026-12-07")
    N.not_ekle(ay, "Pazar dinlenme", tarih="2026-12-13")
    N.not_ekle(ay, "Önceki hafta", tarih="2026-12-06")
    s = N.haftalik_ozet(ay)
    assert (s["baslangic"], s["bitis"]) == ("2026-12-07", "2026-12-13")
    assert s["toplam_not"] == 2
    assert [g["gun"] for g in s["gunler"]] == list(N.GUNLER)
    assert s["gunler"][0]["notlar"][0]["metin"] == "Pazartesi işi"
    assert s["gunler"][6]["not_sayisi"] == 1
    assert N.haftalik_ozet(ay, "06.12.2026")["toplam_not"] == 1


# ---------------------------------------------------------------- dışa aktarım


def test_disa_aktar_varsayilan_ve_yedek(ay, saat):
    N.not_ekle(ay, "Aralık notu çğışöü #test", baslik="Deneme")
    N.not_ekle(ay, "Kasım notu", tarih="2026-11-15")
    s = N.notlari_disa_aktar(ay)
    dosya = Path(s["dosya"])
    assert dosya == ay.kok_dizin / "veri" / "disa_aktarim" / "notlar_2026-12-01_2026-12-09.md"
    assert s["not_sayisi"] == 1 and "yedek" not in s
    ham = dosya.read_bytes()
    assert ham.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM
    metin = ham.decode("utf-8-sig")
    assert "## 9 Aralık 2026 Çarşamba" in metin and "çğışöü" in metin and "#test" in metin
    assert "Kasım notu" not in metin
    # ikinci kez: eski dosya yedeklenir
    N.not_ekle(ay, "yeni eklenen")
    s2 = N.notlari_disa_aktar(ay)
    assert Path(s2["yedek"]).read_bytes() == ham
    assert "yeni eklenen" in dosya.read_text(encoding="utf-8-sig")


def test_disa_aktar_izinli_klasore_ve_izin_disina(ortam, ay):
    N.not_ekle(ay, "x")
    s = N.notlari_disa_aktar(ay, "2026-12-01", "2026-12-31", hedef_klasor=str(ortam["belgeler"]))
    assert Path(s["dosya"]).parent == ortam["belgeler"].resolve()
    with pytest.raises(IzinHatasi):
        N.notlari_disa_aktar(ay, hedef_klasor=str(ortam["disari"]))
    with pytest.raises(ValueError, match="sonra olamaz"):
        N.notlari_disa_aktar(ay, "2026-12-09", "2026-12-01")


# ---------------------------------------------------------------- kayıt + ajan döngüsü


def test_tum_araclar_benzersiz_ve_semalari_gecerli():
    araclar = tum_araclar()
    kayit = AracKaydi(araclar)  # aynı ad iki kez olursa hata verir
    for ad in ("not_ekle", "notlari_ara", "not_guncelle", "not_arsivle", "gunluk_ozet",
               "haftalik_ozet", "notlari_disa_aktar", "dosya_ara"):
        assert ad in kayit
    for a in araclar:
        t = a.ollama_tanimi()["function"]
        assert set(t["parameters"].get("required", [])) <= set(t["parameters"]["properties"])


def test_ajan_not_al_ve_ozetle(ay):
    llm = MockLLM([
        AracCagrisi("not_ekle", {"metin": "Yarın 10'da dişçi #sağlık", "tur": "not"}),
        "Not aldım.",
    ])
    kayit = AracKaydi(tum_araclar())
    s = Ajan(llm, kayit, ay).calistir("yarın 10'da dişçi var, not al")
    assert s.durum == "tamam" and s.arac_cagrilari[0].basarili
    llm2 = MockLLM([AracCagrisi("gunluk_ozet", {}), "Bugün 1 not var: dişçi randevusu."])
    s2 = Ajan(llm2, kayit, ay).calistir("bugün ne not aldım?")
    assert s2.arac_cagrilari[0].sonuc["notlar"][0]["etiketler"] == ["sağlık"]


def test_ajan_id_metin_olarak_gelirse_duzeltilir(ay):
    N.not_ekle(ay, "silinecek gibi")
    llm = MockLLM([AracCagrisi("not_arsivle", {"id": "1"}), "Arşive aldım."])
    s = Ajan(llm, AracKaydi(tum_araclar()), ay).calistir("1 numaralı notu sil")
    assert s.arac_cagrilari[0].basarili and s.arac_cagrilari[0].sonuc["arsiv"] is True


def test_ajan_hatali_tarih_modele_doner(ay):
    llm = MockLLM([AracCagrisi("gunluk_ozet", {"tarih": "geçen hafta"}), "Tarihi anlayamadım."])
    s = Ajan(llm, AracKaydi(tum_araclar()), ay).calistir("geçen haftanın özeti")
    assert not s.arac_cagrilari[0].basarili and "Tarih anlaşılmadı" in s.arac_cagrilari[0].hata


def test_tr_kucuk_harf():
    assert N.tr_kucuk("İŞ") == "iş" and N.tr_kucuk("IRMAK") == "ırmak"
    assert N._etiket_listesi("İzmir, IŞIK") == ["izmir", "ışık"]
