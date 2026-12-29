"""koordinat_cevir: saf Python Transversal Merkatör (Krüger 6. derece) testleri.

Başvuru değerleri 2026-12-29'da bulutta pyproj 3.8 / PROJ ile EPSG tanımlarından üretildi ve buraya
SABİT yazıldı (PC'de pyproj gerekmez):
  UTM: EPSG:4326 -> EPSG:326xx (WGS84 / UTM xxN)
  TM3: EPSG:5252 (TUREF) -> EPSG:5253..5259 (TUREF / TM27..TM45), GRS80, k0=1, x0=500000.
pyproj kuruluysa ayrıca rastgele 2000 noktada doğrudan karşılaştırılır (kurulu değilse atlanır).
"""

import json
import math
import random

import pytest

from asistan.ajan import Ajan
from asistan.araclar import AracKaydi, tum_araclar
from asistan.araclar.koordinat import KoordinatHatasi, dms, geri, ileri, koordinat_cevir
from asistan.llm import AracCagrisi, MockLLM

# ad, enlem, boylam, utm dilim, utm sağa, utm yukarı, tm3 orta meridyen, tm3 sağa, tm3 yukarı
BASVURU = [
    ("Ankara Kızılay", 39.92077, 32.85411, 36, 487532.4902, 4418973.71, 33, 487527.5012, 4420742.0067),
    ("İstanbul Galata", 41.02563, 28.97418, 35, 665971.8362, 4543479.5141, 30, 413725.2387, 4543926.5923),
    ("Erzurum", 39.904, 41.267, 37, 693790.2099, 4419562.3523, 42, 437318.4293, 4419127.013),
    ("Edirne", 41.677, 26.555, 35, 462960.3298, 4614010.5605, 27, 462945.508, 4615856.9031),
    ("Hakkari", 37.574, 43.74, 38, 388736.1849, 4159297.2347, 45, 388691.6615, 4160961.6193),
]

MM = 0.001


@pytest.mark.parametrize("ad,la,lo,z,ue,un,cm,te,tn", BASVURU, ids=[b[0] for b in BASVURU])
def test_cografi_to_utm_ve_tm3_epsg_ile_ayni(ad, la, lo, z, ue, un, cm, te, tn):
    u = koordinat_cevir(None, girdi="cografi", cikti="utm", enlem=la, boylam=lo)
    assert u["dilim"] == z and u["orta_meridyen"] == 6 * z - 183
    assert abs(u["saga"] - ue) < MM and abs(u["yukari"] - un) < MM
    t = koordinat_cevir(None, girdi="cografi", cikti="tm3", enlem=la, boylam=lo)
    assert t["orta_meridyen"] == cm
    assert abs(t["saga"] - te) < MM and abs(t["yukari"] - tn) < MM


@pytest.mark.parametrize("ad,la,lo,z,ue,un,cm,te,tn", BASVURU, ids=[b[0] for b in BASVURU])
def test_geri_donusum(ad, la, lo, z, ue, un, cm, te, tn):
    g = koordinat_cevir(None, girdi="utm", cikti="cografi", saga=ue, yukari=un, dilim=z)
    assert abs(g["enlem"] - la) < 1e-8 and abs(g["boylam"] - lo) < 1e-8
    g = koordinat_cevir(None, girdi="tm3", cikti="cografi", saga=te, yukari=tn, dilim=cm)
    assert abs(g["enlem"] - la) < 1e-8 and abs(g["boylam"] - lo) < 1e-8
    # UTM -> TM3 doğrudan
    t = koordinat_cevir(None, girdi="utm", cikti="tm3", saga=ue, yukari=un, dilim=z, hedef_dilim=cm)
    assert abs(t["saga"] - te) < MM and abs(t["yukari"] - tn) < MM


def test_gidis_donus_dilim_kenari_dahil():
    rnd = random.Random(7)
    for _ in range(2000):
        orta = rnd.choice([27, 30, 33, 36, 39, 42, 45])
        la = rnd.uniform(35, 43)
        lo = orta + rnd.uniform(-3.5, 3.5)
        for k0 in (1.0, 0.9996):
            e, n = ileri(la, lo, orta, k0)
            la2, lo2 = geri(e, n, orta, k0)
            assert abs(la2 - la) < 1e-11 and abs(lo2 - lo) < 1e-11


def test_pyproj_ile_rastgele_karsilastirma():
    pyproj = pytest.importorskip("pyproj")
    rnd = random.Random(3)
    en_kotu = 0.0
    for _ in range(2000):
        orta = rnd.choice([27, 30, 33, 36, 39, 42, 45])
        k0 = rnd.choice([1.0, 0.9996])
        la, lo = rnd.uniform(35, 43), orta + rnd.uniform(-3.5, 3.5)
        p = pyproj.Proj(f"+proj=tmerc +lat_0=0 +lon_0={orta} +k={k0} +x_0=500000 +y_0=0 +ellps=GRS80 +units=m")
        E, N = p(lo, la)
        e, n = ileri(la, lo, orta, k0)
        en_kotu = max(en_kotu, abs(E - e), abs(N - n))
    assert en_kotu < 1e-6  # mikrometre altı (ölçülen: ~4e-9 m)


def test_dilim_elle_verilince_uzaksa_uyari():
    # Ankara 32.85° D: UTM 36 / TM3 33 otomatik. Komşu dilim elle verilebilir ama standart dışı -> uyarı.
    t = koordinat_cevir(None, girdi="cografi", cikti="tm3", enlem=39.92, boylam=32.85, hedef_dilim=30)
    assert t["orta_meridyen"] == 30 and t["uyarilar"]  # 2.85° > 1.5°+0.5°
    u = koordinat_cevir(None, girdi="cografi", cikti="utm", enlem=39.92, boylam=32.85, hedef_dilim=35)
    assert u["dilim"] == 35 and u["uyarilar"]  # 5.85° > 3°+0.5°
    t = koordinat_cevir(None, girdi="cografi", cikti="tm3", enlem=39.92, boylam=32.85)
    assert "uyarilar" not in t


def test_utm_dilim_degistirme():
    u36 = koordinat_cevir(None, girdi="cografi", cikti="utm", enlem=40.0, boylam=33.1)
    u35 = koordinat_cevir(None, girdi="utm", cikti="utm", saga=u36["saga"], yukari=u36["yukari"], dilim=36,
                          hedef_dilim=35)
    beklenen = ileri(40.0, 33.1, 27, 0.9996)
    assert abs(u35["saga"] - beklenen[0]) < MM and abs(u35["yukari"] - beklenen[1]) < MM


@pytest.mark.parametrize("arg,parca", [
    (dict(girdi="cografi", cikti="utm", enlem=95, boylam=32), "Enlem"),
    (dict(girdi="cografi", cikti="utm", enlem=32.8, boylam=239.9), "Boylam"),
    (dict(girdi="cografi", cikti="utm", enlem=-33.9, boylam=18.4), "Güney"),
    (dict(girdi="cografi", cikti="utm", enlem=39.9), "boylam"),
    (dict(girdi="cografi", cikti="utm", enlem=39.9, boylam=32.8, saga=500000), "saga/yukari verme"),
    (dict(girdi="utm", cikti="cografi", saga=487532, yukari=4418973), "dilim"),
    (dict(girdi="utm", cikti="cografi", saga=36487532, yukari=4418973, dilim=36), "dilim numarası"),
    (dict(girdi="utm", cikti="cografi", saga=4418973, yukari=487532, dilim=36), "yer değiştirmiş"),
    (dict(girdi="utm", cikti="cografi", saga=487532, yukari=4418973, dilim=61), "1-60"),
    (dict(girdi="tm3", cikti="cografi", saga=487527, yukari=4420742, dilim=36.5), "tam sayı"),
    (dict(girdi="tm3", cikti="cografi", saga=487527, yukari=4420742, dilim=35), "3'ün katı"),
    (dict(girdi="cografi", cikti="tm3", enlem="39° 55' 14\"", boylam=32.85), "ondalık"),
    (dict(girdi="ed50", cikti="utm", enlem=39.9, boylam=32.8), "şunlardan"),
])
def test_anlasilir_hatalar(arg, parca):
    with pytest.raises(KoordinatHatasi) as h:
        koordinat_cevir(None, **arg)
    assert parca in str(h.value)


def test_turkce_ondalik_virgul_ve_dms_gosterimi():
    g = koordinat_cevir(None, girdi="cografi", cikti="cografi", enlem="39,925", boylam="32,85")
    assert g["enlem"] == 39.925
    assert g["enlem_dms"] == '39° 55\' 30.0000" K'
    assert dms(-0.5, "K", "G") == '0° 30\' 00.0000" G'
    assert dms(32.999999999, "D", "B").startswith("33° 00' 00.0000")


def test_sonuc_json_ve_uyari_metinleri():
    r = koordinat_cevir(None, girdi="cografi", cikti="tm3", enlem=39.92077, boylam=32.85411)
    json.dumps(r, ensure_ascii=False)
    assert "ED50" in r["not"] and "GRS80" in r["elipsoit"]


def test_arac_semasi_ve_etiket():
    from asistan.araclar.etiketler import ARAC_ETIKETLERI, parametre_etiketi
    arac = AracKaydi(tum_araclar()).al("koordinat_cevir")
    assert arac is not None and not arac.degistirir
    assert "koordinat_cevir" in ARAC_ETIKETLERI
    assert parametre_etiketi("koordinat_cevir", "saga").startswith("Sağa")
    # model sayıyı metin verirse şema düzeltir
    assert arac.dogrula({"girdi": "utm", "cikti": "cografi", "saga": "487532,49", "yukari": "4418973.71",
                         "dilim": "36"})["dilim"] == 36
    tanim = json.dumps(arac.ollama_tanimi(), ensure_ascii=False)
    assert len(tanim) <= 650, len(tanim)


def test_ajan_mockllm_hata_sonra_dogru(ortam):
    """Model önce dilimi unutur, hata mesajını görüp düzeltir; cevap aracın sayısını kullanır."""
    llm = MockLLM([
        [AracCagrisi("koordinat_cevir", {"girdi": "utm", "cikti": "cografi", "saga": 487532.49, "yukari": 4418973.71})],
        [AracCagrisi("koordinat_cevir", {"girdi": "utm", "cikti": "cografi", "saga": 487532.49, "yukari": 4418973.71,
                                         "dilim": 36})],
        "Enlem 39.920770, boylam 32.854110 (Kızılay).",
    ])
    sonuc = Ajan(llm, AracKaydi(tum_araclar()), ortam["ayarlar"]).calistir(
        "UTM 36 dilimde 487532.49 / 4418973.71 noktası nerede?")
    assert [c.basarili for c in sonuc.arac_cagrilari] == [False, True]
    assert "dilim" in sonuc.arac_cagrilari[0].hata
    r = sonuc.arac_cagrilari[1].sonuc
    assert abs(r["enlem"] - 39.92077) < 1e-7 and abs(r["boylam"] - 32.85411) < 1e-7
