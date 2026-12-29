"""Bağlamı küçültme: araç tanımlarının boyutu ve sohbet geçmişinin karakter bütçesine sığdırılması."""

import copy
import json

import pytest
from fastapi.testclient import TestClient

from asistan.ajan import Ajan
from asistan.araclar import AracKaydi, tum_araclar
from asistan.araclar.hesap import HesapHatasi, geometri
from asistan.baglam import gecmis_butcesi, gecmisi_sigdir
from asistan.config import AyarHatasi, ayarlari_dogrula
from asistan.llm import AracCagrisi, MockLLM
from asistan.llm.olcum import mesaj_karakteri
from asistan.web import uygulama_olustur


# ---------------- araç tanımları ----------------

def _tanimlar():
    return AracKaydi(tum_araclar()).ollama_tanimlari()


def test_arac_tanimlari_kucultuldu():
    """Eskiden 12.805 karakterdi (2026-12-16 ölçümü). Bu sınır geri büyümeyi yakalar.
    2026-12-19: silinecekten_geri_al eklendi (+267 karakter, 9.137) → sınır 9.200.
    2026-12-22: hafizaya_yaz + hafizadan_unut eklendi (+497 karakter, 9.634) → sınır 9.700.
    2026-12-25: tarih_hesapla'ya is_gunu_ekle + tatiller işlemleri (+87 karakter, 9.721) → sınır 9.800.
    2026-12-29: koordinat_cevir eklendi (+615 karakter ≈ 180 token, 10.336) → sınır 10.400. Bilinçli karar:
    8192 token'lık bağlamın ~%2'si; ayrı araç, birim_cevir'e sıkıştırmaktan daha az yanlış seçime yol açar."""
    metin = json.dumps(_tanimlar(), ensure_ascii=False)
    assert len(metin) <= 10400, len(metin)


def test_arac_aciklamalari_kisa_ve_dolu():
    for t in _tanimlar():
        f = t["function"]
        assert 10 <= len(f["description"]) <= 200, f["name"]
        p = f["parameters"]
        assert p["type"] == "object"
        for z in p.get("required", []):
            assert z in p["properties"], (f["name"], z)
        assert p.get("required", None) != []  # boş liste gönderilmez (bağlam tasarrufu)


def test_onemli_yonlendirmeler_aciklamalarda_duruyor():
    """Kısaltırken anlamı bozmadık mı: güvenlik ve araç seçimi için kritik ifadeler kalmalı."""
    acik = {t["function"]["name"]: t["function"]["description"] for t in _tanimlar()}
    assert "SİLİNMEZ" in acik["dosya_sil_istegi"] and "_silinecek" in acik["dosya_sil_istegi"]
    assert "SİLİNMEZ" in acik["not_arsivle"]
    assert "ÖNERİ" in acik["klasor_duzen_onerisi"] and "taşımaz" in acik["klasor_duzen_onerisi"]
    assert "onaylayınca" in acik["klasor_duzenle_uygula"]
    assert "dosya_oku yerine" in acik["belge_ozetle"]
    assert "KESİN" in acik["hesapla"] and "%18" in acik["hesapla"]
    assert "kafadan" in acik["xlsx_analiz"]
    assert "toplam_satiri" in acik["xlsx_olustur"]
    for ad in ("dahilden_haric", "degisim", "indir"):
        assert ad in acik["yuzde_hesapla"]


def test_semadan_cikan_parametre_fonksiyonda_varsayilanla_calisir(ortam):
    """basamak birim/geometri/yüzde şemasından çıktı ama Python çağrısı hâlâ kabul ediyor."""
    from asistan.araclar.hesap import birim_cevir
    assert birim_cevir(ortam["ayarlar"], 1, "km", "m", basamak=2)["sayi"] == 1000


def test_kisa_aciklamanin_eksigini_hata_mesaji_tamamlar(ortam):
    with pytest.raises(HesapHatasi) as e:
        geometri(ortam["ayarlar"], "dikdortgen", en=3)
    assert "'boy'" in str(e.value) and "ya da" in str(e.value)


def test_sistem_mesaji_tarih_yazimini_anlatir():
    from asistan.ajan import VARSAYILAN_SISTEM
    assert "09.12.2026" in VARSAYILAN_SISTEM and "bugün" in VARSAYILAN_SISTEM


# ---------------- geçmiş bütçesi ----------------

def _tur(i: int, sonuc_boyu: int = 0) -> list[dict]:
    t = [{"role": "user", "content": f"soru {i}"}]
    if sonuc_boyu:
        t += [
            {"role": "assistant", "content": "",
             "tool_calls": [{"function": {"name": "dosya_oku", "arguments": {"yol": f"D:\\b{i}.txt"}}}]},
            {"role": "tool", "tool_name": "dosya_oku",
             "content": json.dumps({"basarili": True, "sonuc": {"dosya": f"b{i}.txt", "id": i,
                                                                "metin": "ğ" * sonuc_boyu}},
                                   ensure_ascii=False)},
        ]
    t.append({"role": "assistant", "content": f"cevap {i}: toplam {i * 100} TL"})
    return t


def _gecmis(n: int, sonuc_boyu: int = 0) -> list[dict]:
    return [{"role": "system", "content": "sistem"}] + [m for i in range(n) for m in _tur(i, sonuc_boyu)]


def _yapi_saglam(mesajlar: list[dict]) -> None:
    """Her araç sonucu, aynı turda kendisinden önce gelen bir araç çağrısına bağlı olmalı; ilk mesaj kullanıcı."""
    assert mesajlar and mesajlar[0]["role"] == "user"
    bekleyen = 0
    for m in mesajlar:
        if m["role"] == "user":
            assert bekleyen == 0
        if m["role"] == "assistant" and m.get("tool_calls"):
            bekleyen += len(m["tool_calls"])
        if m["role"] == "tool":
            assert bekleyen > 0
            bekleyen -= 1
            json.loads(m["content"])  # geçerli JSON


def test_sigan_gecmise_dokunulmaz():
    g = _gecmis(3, 200)
    assert gecmisi_sigdir(g, 100_000) == g[1:]  # sadece sistem mesajı çıkar


def test_eski_arac_sonuclari_once_kisalir_son_tur_tam_kalir():
    g = _gecmis(4, 3000)
    k = gecmisi_sigdir(g, 5000)
    _yapi_saglam(k)
    assert mesaj_karakteri(k) <= 5000
    araclar = [m for m in k if m["role"] == "tool"]
    assert len(araclar) == 4  # hiçbir araç sonucu atılmadı, sadece kısaldı
    assert all(len(m["content"]) <= 400 for m in araclar[:-1])
    son = json.loads(araclar[-1]["content"])
    assert len(son["sonuc"]["metin"]) == 3000  # son tur dokunulmadı
    eski = json.loads(araclar[0]["content"])
    assert eski["sonuc"]["dosya"] == "b0.txt" and eski["sonuc"]["id"] == 0  # kısa alanlar korundu
    assert "uyari" in eski


def test_sonra_eski_arac_mesajlari_cikar_metin_korunur():
    g = _gecmis(12, 3000)
    k = gecmisi_sigdir(g, 6000)
    _yapi_saglam(k)
    assert mesaj_karakteri(k) <= 6000
    metinler = [m["content"] for m in k if m["role"] in ("user", "assistant") and not m.get("tool_calls")]
    assert "soru 0" in metinler and "cevap 0: toplam 0 TL" in metinler  # en eski tur metni hâlâ duruyor
    assert sum(1 for m in k if m["role"] == "tool") >= 1
    assert json.loads(k[-2]["content"])["sonuc"]["metin"] == "ğ" * 3000  # son turun sonucu tam


def test_en_sonda_eski_turlar_atilir_son_tur_her_zaman_kalir():
    g = [{"role": "system", "content": "s"}]
    for i in range(30):
        g += [{"role": "user", "content": f"u{i} " + "x" * 500}, {"role": "assistant", "content": f"a{i}"}]
    k = gecmisi_sigdir(g, 3000)
    _yapi_saglam(k)
    assert mesaj_karakteri(k) <= 3000 and k[-1]["content"] == "a29"
    # Son tur tek başına bütçeyi aşsa da atılmaz (bu turun sonucu modele gitmek zorunda).
    k2 = gecmisi_sigdir(_gecmis(1, 9000), 1000)
    assert len(k2) == 4


def test_mesaj_sayisi_siniri_ve_tur_siniri():
    g = _gecmis(30, 0)
    k = gecmisi_sigdir(g, 10**9, azami_mesaj=10)
    assert len(k) <= 10 and k[0]["role"] == "user" and k[-1]["content"] == "cevap 29: toplam 2900 TL"


def test_girdi_degismez():
    g = _gecmis(6, 3000)
    once = copy.deepcopy(g)
    gecmisi_sigdir(g, 2000)
    assert g == once


def test_bas_tarafta_yarim_parca_atilir():
    g = [{"role": "tool", "content": "{}"}, {"role": "assistant", "content": "yarım"}] + _gecmis(2)[1:]
    k = gecmisi_sigdir(g, 10**6)
    assert k[0]["content"] == "soru 0"


def test_butce_baglama_orantili():
    assert gecmis_butcesi(8192) == 6000
    assert gecmis_butcesi(12288) == 9000
    assert gecmis_butcesi(2048) == 2000


# ---------------- ajan ve web ----------------

def test_ajan_gecmisi_butceye_sigdirir(ortam):
    llm = MockLLM(["tamam"])
    Ajan(llm, AracKaydi(tum_araclar()), ortam["ayarlar"]).calistir("yeni soru", _gecmis(20, 3000))
    giden = llm.cagrilar[0]["mesajlar"]
    assert giden[0]["role"] == "system" and giden[-1]["content"] == "yeni soru"
    assert mesaj_karakteri(giden[1:-1]) <= gecmis_butcesi(8192)
    _yapi_saglam(giden[1:])


def test_config_baglam_token(ortam):
    temel = {"kok_dizin": str(ortam["kok"]), "izinli_klasorler": [str(ortam["disk"])]}
    assert ayarlari_dogrula(temel).baglam_token == 8192
    assert ayarlari_dogrula({**temel, "baglam_token": 12288}).baglam_token == 12288
    for kotu in (1000, 100_000, "8192", True, 8192.0):
        with pytest.raises(AyarHatasi):
            ayarlari_dogrula({**temel, "baglam_token": kotu})


def test_ornek_config_gecerli_ve_baglam_icerir():
    from pathlib import Path

    import yaml
    ham = yaml.safe_load(Path(__file__).resolve().parents[1].joinpath("config.ornek.yaml").read_text("utf-8"))
    assert ham["baglam_token"] == 8192


def test_web_uzun_sohbette_model_cagrisi_sinirli_kalir(ortam):
    """10 tur boyunca her turda ~5.000 karakterlik bir dosya okunuyor. Eskiden (son 40 mesaj)
    modele giden mesajlar 45.000 karaktere çıkıyordu (ölçüldü); şimdi bütçe + son tur ile sınırlı."""
    b = ortam["belgeler"]
    for i in range(10):
        (b / f"rapor{i}.txt").write_text(f"RAPOR-{i} " + "Türkçe metin satırı. " * 230, encoding="utf-8")
    senaryo = []
    for i in range(10):
        senaryo += [AracCagrisi("dosya_oku", {"yol": str(b / f"rapor{i}.txt")}), f"Rapor {i} okundu, özet: RAPOR-{i}."]
    llm = MockLLM(senaryo)
    app = uygulama_olustur(ortam["ayarlar"], llm)
    c = TestClient(app, base_url="http://127.0.0.1:8765")
    c.headers["X-Asistan-Anahtar"] = app.state.sunucu.anahtar
    sid = None
    for i in range(10):
        r = c.post("/api/sohbet", json={"mesaj": f"rapor{i}.txt dosyasını oku", "sohbet_id": sid}).json()
        sid = r["sohbet_id"]
        assert r["cevap"] == f"Rapor {i} okundu, özet: RAPOR-{i}."
    en_buyuk = max(mesaj_karakteri(cg["mesajlar"]) for cg in llm.cagrilar)
    # bütçe (6000) + sistem mesajı + bu turun kullanıcı mesajı ve dosya sonucu (≤ 6000)
    assert en_buyuk <= 6000 + 700 + 100 + 6200, en_buyuk
    son = llm.cagrilar[-1]["mesajlar"]
    _yapi_saglam(son[1:])
    metin = " ".join(m.get("content") or "" for m in son)
    assert "Rapor 0 okundu" in metin or "rapor0" in metin or "Rapor 5 okundu" in metin


def test_baglam_token_ollamaya_num_ctx_olarak_gider():
    import httpx

    from asistan.llm import OllamaLLM
    gelen = {}

    def isleyici(req):
        gelen["govde"] = json.loads(req.content)
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "tamam"}, "done": True})

    llm = OllamaLLM("m", secenekler={"num_ctx": 12288},
                    istemci=httpx.Client(transport=httpx.MockTransport(isleyici)))
    llm.sohbet([{"role": "user", "content": "x"}])
    assert gelen["govde"]["options"] == {"temperature": 0.2, "num_ctx": 12288}


def test_her_ollama_istemcisi_configteki_baglami_kullanir():
    """Sunucu, model seçimi, kurulum kontrolü ve deneme betiği aynı num_ctx ile çalışmalı."""
    from pathlib import Path
    kok = Path(__file__).resolve().parents[1]
    for yol in ("asistan/web/sunucu.py", "scripts/model_sec.py", "scripts/kurulum_yardimci.py", "scripts/ollama_dene.py"):
        metin = (kok / yol).read_text(encoding="utf-8")
        assert "OllamaLLM(" in metin and '"num_ctx": ayarlar.baglam_token' in metin, yol


# ---------------- bağlam raporu (PC'de num_ctx kararı) ----------------

def _cagri(pe, uyari=False):
    k = {"islem": "llm_cagrisi", "mesaj_karakter": pe * 2, "arac_tanimi_karakter": pe, "prompt_eval_count": pe}
    if uyari:
        k["baglam_uyarisi"] = "dolu"
    return k


def test_baglam_raporu_olcum_yok():
    from asistan.baglam import baglam_raporu
    r = baglam_raporu([{"islem": "arac:hesapla"}, {"islem": "llm_cagrisi", "mesaj_karakter": 10}], 8192)
    assert r["cagri_sayisi"] == 0 and "Henüz ölçüm yok" in r["oneri"]


def test_baglam_raporu_kararlar():
    from asistan.baglam import baglam_raporu
    az = baglam_raporu([_cagri(2000), _cagri(3000)], 8192)
    assert "yetiyor" in az["oneri"] and az["karakter_per_token"] == 3.0 and az["en_buyuk_token"] == 3000
    sinir = baglam_raporu([_cagri(6000)], 8192)
    assert "Sınırda" in sinir["oneri"]
    dolu = baglam_raporu([_cagri(3000), _cagri(7900, uyari=True)], 8192)
    assert "12288" in dolu["oneri"] and dolu["uyari_sayisi"] == 1


def test_baglam_raporu_betigi(ortam, tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    import yaml

    from asistan.islem_log import islem_kaydet
    islem_kaydet(ortam["ayarlar"], "llm_cagrisi", **{k: v for k, v in _cagri(7600).items() if k != "islem"})
    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml.safe_dump({"kok_dizin": str(ortam["kok"]), "izinli_klasorler": [str(ortam["disk"])]}),
                   encoding="utf-8")
    kok = Path(__file__).resolve().parents[1]
    once = ortam["ayarlar"].islem_log_dosyasi.read_bytes()
    p = subprocess.run([sys.executable, str(kok / "scripts" / "baglam_raporu.py"), str(cfg)],
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert p.returncode == 0, p.stderr
    assert "En büyük istem (token): 7600" in p.stdout and "12288" in p.stdout
    assert ortam["ayarlar"].islem_log_dosyasi.read_bytes() == once  # log değişmedi
