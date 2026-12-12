"""Web arayüzü testleri: FastAPI TestClient + MockLLM ile uçtan uca.

Gerçek tarayıcıda ve gerçek modelle (Ollama) PC'de test EDİLMEDİ.
"""

import json

import pytest
from fastapi.testclient import TestClient

from asistan.ajan import Ajan
from asistan.araclar import Arac, AracKaydi, tum_araclar
from asistan.config import ayarlari_dogrula
from asistan.islem_log import islemleri_oku
from asistan.llm import AracCagrisi, MockLLM
from asistan.web import uygulama_olustur
from asistan.web.sunucu import dosya_adi_temizle, gecmisi_kirp

PORT = 8765
HOST = f"127.0.0.1:{PORT}"


def _istemci(app):
    return TestClient(app, base_url=f"http://{HOST}")


@pytest.fixture
def kur(ortam):
    def _kur(senaryo, kayit=None):
        llm = MockLLM(senaryo)
        app = uygulama_olustur(ortam["ayarlar"], llm, kayit)
        c = _istemci(app)
        c.headers["X-Asistan-Anahtar"] = app.state.sunucu.anahtar
        return c, llm, app

    return _kur


# ---------------- sayfa ve güvenlik katmanı ----------------

def test_ana_sayfa_turkce_ve_anahtar_gomulu(kur):
    c, _, app = kur([])
    r = c.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert 'lang="tr"' in r.text and "Gönder" in r.text
    assert app.state.sunucu.anahtar in r.text
    assert "__ANAHTAR__" not in r.text
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]


def test_sayfa_dis_kaynak_kullanmaz(kur):
    """İnternetsiz çalışmalı: CDN, dış font, dış script yok."""
    c, _, _ = kur([])
    html = c.get("/").text
    assert "http://" not in html and "https://" not in html
    assert "//cdn" not in html


def test_sayfa_model_ciktisini_html_olarak_eklemez(kur):
    """XSS önlemi: model/araç çıktısı innerHTML ile değil textContent ile eklenir."""
    c, _, _ = kur([])
    html = c.get("/").text
    assert "innerHTML" not in html
    assert "textContent" in html


def test_anahtarsiz_post_reddedilir(kur):
    c, llm, app = kur(["merhaba"])
    r = c.post("/api/sohbet", json={"mesaj": "selam"}, headers={"X-Asistan-Anahtar": "yanlis"})
    assert r.status_code == 403
    del c.headers["X-Asistan-Anahtar"]
    assert c.post("/api/sohbet", json={"mesaj": "selam"}).status_code == 403
    assert llm.cagrilar == []  # model hiç çağrılmadı


def test_baska_siteden_istek_reddedilir(kur):
    """CSRF: kötü niyetli bir site tarayıcı üzerinden istek atsa bile Origin yüzünden reddedilir."""
    c, llm, _ = kur(["merhaba"])
    r = c.post("/api/sohbet", json={"mesaj": "selam"}, headers={"Origin": "https://kotu.example"})
    assert r.status_code == 403
    assert llm.cagrilar == []


def test_yerel_origin_kabul(kur):
    c, _, _ = kur(["merhaba", "selam"])
    assert c.post("/api/sohbet", json={"mesaj": "a"}, headers={"Origin": f"http://{HOST}"}).status_code == 200
    assert c.post("/api/sohbet", json={"mesaj": "b"}, headers={"Origin": f"http://localhost:{PORT}"}).status_code == 200


def test_dns_rebinding_host_reddedilir(ortam):
    app = uygulama_olustur(ortam["ayarlar"], MockLLM([]))
    c = TestClient(app, base_url="http://kotu.example:8765")
    assert c.get("/").status_code == 403
    assert c.get("/api/durum").status_code == 403
    c2 = TestClient(app, base_url="http://127.0.0.1:9999")  # yanlış port
    assert c2.get("/").status_code == 403


def test_anahtar_her_acilista_farkli(ortam):
    a = uygulama_olustur(ortam["ayarlar"], MockLLM([])).state.sunucu.anahtar
    b = uygulama_olustur(ortam["ayarlar"], MockLLM([])).state.sunucu.anahtar
    assert a != b and len(a) >= 32


def test_api_belgeleri_kapali(kur):
    c, _, _ = kur([])
    for yol in ("/docs", "/redoc", "/openapi.json"):
        assert c.get(yol).status_code == 404


# ---------------- sohbet ----------------

def test_basit_sohbet_ve_gecmis(kur):
    c, llm, _ = kur(["Merhaba Doğukan!", "Az önce merhaba dedin."])
    r = c.post("/api/sohbet", json={"mesaj": "merhaba"}).json()
    assert r["cevap"] == "Merhaba Doğukan!" and r["durum"] == "tamam" and r["onay"] is None
    sid = r["sohbet_id"]
    r2 = c.post("/api/sohbet", json={"mesaj": "ne dedim?", "sohbet_id": sid}).json()
    assert r2["sohbet_id"] == sid
    giden = llm.cagrilar[1]["mesajlar"]
    icerikler = [m["content"] for m in giden]
    assert "merhaba" in icerikler and "Merhaba Doğukan!" in icerikler and icerikler[-1] == "ne dedim?"
    assert sum(1 for m in giden if m["role"] == "system") == 1


def test_bos_ve_cok_uzun_mesaj_reddedilir(kur):
    c, llm, _ = kur([])
    assert c.post("/api/sohbet", json={"mesaj": ""}).status_code == 422
    assert c.post("/api/sohbet", json={"mesaj": "a" * 20001}).status_code == 422
    assert llm.cagrilar == []


def test_yeni_sohbet_gecmisi_tasimaz(kur):
    c, llm, _ = kur(["bir", "iki"])
    sid = c.post("/api/sohbet", json={"mesaj": "gizli bilgi"}).json()["sohbet_id"]
    yeni = c.post("/api/yeni").json()["sohbet_id"]
    assert yeni != sid
    c.post("/api/sohbet", json={"mesaj": "selam", "sohbet_id": yeni})
    assert all(m["content"] != "gizli bilgi" for m in llm.cagrilar[1]["mesajlar"])


def test_bilinmeyen_sohbet_id_yeni_sohbet_acar(kur):
    c, _, _ = kur(["tamam"])
    r = c.post("/api/sohbet", json={"mesaj": "x", "sohbet_id": "yok-boyle"}).json()
    assert r["sohbet_id"] != "yok-boyle" and r["cevap"] == "tamam"


def test_onay_istemeyen_arac_dogrudan_calisir(kur, ortam):
    (ortam["belgeler"] / "a.txt").write_text("x", encoding="utf-8")
    c, _, _ = kur([
        AracCagrisi("dosya_listele", {"yol": str(ortam["belgeler"])}),
        "Belgelerde a.txt var.",
    ])
    r = c.post("/api/sohbet", json={"mesaj": "belgelerde ne var"}).json()
    assert r["durum"] == "tamam" and r["cevap"] == "Belgelerde a.txt var."
    assert len(r["araclar"]) == 1 and r["araclar"][0]["ad"] == "dosya_listele"
    assert r["araclar"][0]["basarili"] and "a.txt" in r["araclar"][0]["ozet"]


def test_hesap_araci_onay_istemez(kur):
    c, _, _ = kur([AracCagrisi("hesapla", {"ifade": "1500*%18"}), "270"])
    r = c.post("/api/sohbet", json={"mesaj": "1500'ün %18'i"}).json()
    assert r["durum"] == "tamam" and r["araclar"][0]["basarili"]


def test_not_ekle_varsayilan_onay_istemez(kur):
    c, _, _ = kur([AracCagrisi("not_ekle", {"metin": "süt al"}), "Not alındı."])
    r = c.post("/api/sohbet", json={"mesaj": "süt al diye not al"}).json()
    assert r["durum"] == "tamam" and r["araclar"][0]["basarili"]


# ---------------- onay akışı ----------------

def _tasima_senaryosu(ortam, son="Taşıdım."):
    return [
        AracCagrisi("dosya_tasi", {"kaynak": str(ortam["belgeler"] / "rapor.txt"),
                                   "hedef": str(ortam["disk"] / "Arsiv")}),
        son,
    ]


def test_tasima_onay_ister_ve_onaylaninca_yapar(kur, ortam):
    kaynak = ortam["belgeler"] / "rapor.txt"
    kaynak.write_text("içerik", encoding="utf-8")
    (ortam["disk"] / "Arsiv").mkdir()
    c, llm, _ = kur(_tasima_senaryosu(ortam))
    r = c.post("/api/sohbet", json={"mesaj": "raporu arşive taşı"}).json()
    assert r["durum"] == "onay_bekliyor"
    assert r["onay"]["arac"] == "dosya_tasi"
    assert r["onay"]["argumanlar"]["kaynak"] == str(kaynak)
    assert kaynak.exists()  # onaydan önce DOKUNULMADI
    assert len(llm.cagrilar) == 1

    r2 = c.post("/api/onay", json={"sohbet_id": r["sohbet_id"], "onay_id": r["onay"]["onay_id"], "onay": True}).json()
    assert r2["durum"] == "tamam" and r2["cevap"] == "Taşıdım."
    assert not kaynak.exists() and (ortam["disk"] / "Arsiv" / "rapor.txt").exists()
    assert [a["ad"] for a in r2["araclar"]] == ["dosya_tasi"] and r2["araclar"][0]["basarili"]
    log = islemleri_oku(ortam["ayarlar"])
    assert any(k["islem"] == "web:onay" and k["onaylandi"] is True for k in log)


def test_reddedilince_dosyaya_dokunulmaz_ve_model_bilgilenir(kur, ortam):
    kaynak = ortam["belgeler"] / "rapor.txt"
    kaynak.write_text("içerik", encoding="utf-8")
    (ortam["disk"] / "Arsiv").mkdir()
    c, llm, _ = kur(_tasima_senaryosu(ortam, son="Tamam, taşımadım."))
    r = c.post("/api/sohbet", json={"mesaj": "raporu arşive taşı"}).json()
    r2 = c.post("/api/onay", json={"sohbet_id": r["sohbet_id"], "onay_id": r["onay"]["onay_id"], "onay": False}).json()
    assert r2["cevap"] == "Tamam, taşımadım."
    assert kaynak.exists() and not (ortam["disk"] / "Arsiv" / "rapor.txt").exists()
    son_arac = [m for m in llm.cagrilar[1]["mesajlar"] if m["role"] == "tool"][-1]
    assert "ONAYLAMADI" in son_arac["content"]
    log = islemleri_oku(ortam["ayarlar"])
    assert any(k["islem"] == "arac:dosya_tasi" and k.get("reddedildi") for k in log)


def test_ayni_onay_iki_kez_kullanilamaz(kur, ortam):
    (ortam["belgeler"] / "rapor.txt").write_text("x", encoding="utf-8")
    (ortam["disk"] / "Arsiv").mkdir()
    c, _, _ = kur(_tasima_senaryosu(ortam))
    r = c.post("/api/sohbet", json={"mesaj": "taşı"}).json()
    govde = {"sohbet_id": r["sohbet_id"], "onay_id": r["onay"]["onay_id"], "onay": True}
    assert c.post("/api/onay", json=govde).status_code == 200
    assert c.post("/api/onay", json=govde).status_code == 409


def test_yanlis_onay_id_reddedilir(kur, ortam):
    kaynak = ortam["belgeler"] / "rapor.txt"
    kaynak.write_text("x", encoding="utf-8")
    (ortam["disk"] / "Arsiv").mkdir()
    c, _, _ = kur(_tasima_senaryosu(ortam))
    r = c.post("/api/sohbet", json={"mesaj": "taşı"}).json()
    r2 = c.post("/api/onay", json={"sohbet_id": r["sohbet_id"], "onay_id": "tahmin", "onay": True})
    assert r2.status_code == 409 and kaynak.exists()


def test_onay_beklerken_yeni_mesaj_islemi_iptal_eder(kur, ortam):
    kaynak = ortam["belgeler"] / "rapor.txt"
    kaynak.write_text("x", encoding="utf-8")
    (ortam["disk"] / "Arsiv").mkdir()
    c, llm, _ = kur([*_tasima_senaryosu(ortam)[:1], "Peki, başka bir şey?"])
    r = c.post("/api/sohbet", json={"mesaj": "taşı"}).json()
    eski_onay = r["onay"]["onay_id"]
    r2 = c.post("/api/sohbet", json={"mesaj": "vazgeçtim", "sohbet_id": r["sohbet_id"]}).json()
    assert r2["durum"] == "tamam" and kaynak.exists()
    giden = llm.cagrilar[1]["mesajlar"]
    # Geçmiş tutarlı: tool_calls'tan sonra yapılmadı diyen bir tool mesajı var, sonra yeni kullanıcı mesajı.
    roller = [m["role"] for m in giden]
    assert roller[-3:] == ["assistant", "tool", "user"]
    assert "yapılmadı" in giden[-2]["content"]
    # Eski onay artık geçersiz
    assert c.post("/api/onay", json={"sohbet_id": r["sohbet_id"], "onay_id": eski_onay, "onay": True}).status_code == 409
    assert kaynak.exists()


def test_ayni_turda_iki_degisiklik_iki_ayri_onay(kur, ortam):
    a = ortam["belgeler"] / "a.txt"
    b = ortam["belgeler"] / "b.txt"
    a.write_text("a", encoding="utf-8")
    b.write_text("b", encoding="utf-8")
    c, _, _ = kur([
        [AracCagrisi("dosya_sil_istegi", {"yol": str(a)}), AracCagrisi("dosya_sil_istegi", {"yol": str(b)})],
        "Birini kaldırdım, diğerini bıraktım.",
    ])
    r = c.post("/api/sohbet", json={"mesaj": "a ve b'yi sil"}).json()
    assert r["onay"]["argumanlar"]["yol"] == str(a)
    r2 = c.post("/api/onay", json={"sohbet_id": r["sohbet_id"], "onay_id": r["onay"]["onay_id"], "onay": True}).json()
    assert r2["durum"] == "onay_bekliyor" and r2["onay"]["argumanlar"]["yol"] == str(b)
    assert not a.exists() and (ortam["disk"] / "_silinecek" / "Belgeler" / "a.txt").exists()
    r3 = c.post("/api/onay", json={"sohbet_id": r["sohbet_id"], "onay_id": r2["onay"]["onay_id"], "onay": False}).json()
    assert r3["durum"] == "tamam" and b.exists()


def test_hatali_argumanli_degisiklik_onay_sormadan_modele_doner(kur, ortam):
    c, _, _ = kur([AracCagrisi("dosya_tasi", {"kaynak": "x"}), "Hedefi söylemediniz."])
    r = c.post("/api/sohbet", json={"mesaj": "taşı"}).json()
    assert r["durum"] == "tamam" and r["onay"] is None
    assert not r["araclar"][0]["basarili"] and "zorunlu" in r["araclar"][0]["hata"]


def test_izinsiz_klasor_onaylansa_bile_reddedilir(kur, ortam):
    """Onay butonu güvenlik kuralını aşamaz: izin dışı yol araçta yine reddedilir."""
    disari = ortam["disari"] / "gizli.txt"
    disari.write_text("x", encoding="utf-8")
    c, _, _ = kur([AracCagrisi("dosya_tasi", {"kaynak": str(disari), "hedef": str(ortam["belgeler"])}), "Yapamadım."])
    r = c.post("/api/sohbet", json={"mesaj": "taşı"}).json()
    r2 = c.post("/api/onay", json={"sohbet_id": r["sohbet_id"], "onay_id": r["onay"]["onay_id"], "onay": True}).json()
    assert not r2["araclar"][0]["basarili"] and "İzin yok" in r2["araclar"][0]["hata"]
    assert disari.exists()


def test_onaysiz_araclar_ayari_bos_ise_not_ekle_de_sorar(ortam):
    ayarlar = ayarlari_dogrula({"kok_dizin": str(ortam["kok"]), "izinli_klasorler": [str(ortam["disk"])],
                                "onaysiz_araclar": []})
    app = uygulama_olustur(ayarlar, MockLLM([AracCagrisi("not_ekle", {"metin": "x"})]))
    c = _istemci(app)
    c.headers["X-Asistan-Anahtar"] = app.state.sunucu.anahtar
    assert c.post("/api/sohbet", json={"mesaj": "not al"}).json()["durum"] == "onay_bekliyor"


def test_model_hatasi_sunucuyu_cokertmez(kur):
    def patla(m, a):
        raise RuntimeError("Ollama'ya bağlanılamadı.")

    c, _, _ = kur([patla, "Şimdi buradayım."])
    r = c.post("/api/sohbet", json={"mesaj": "selam"})
    assert r.status_code == 200 and r.json()["durum"] == "model_hatasi"
    assert "bağlanılamadı" in r.json()["cevap"]
    r2 = c.post("/api/sohbet", json={"mesaj": "selam", "sohbet_id": r.json()["sohbet_id"]}).json()
    assert r2["cevap"] == "Şimdi buradayım."


# ---------------- durum ----------------

def test_durum_mock_llm(kur, ortam):
    c, _, _ = kur([])
    d = c.get("/api/durum").json()
    assert d["model"] == ortam["ayarlar"].model
    assert d["ollama"]["erisilebilir"] is None  # MockLLM'de modeller() yok
    araclar = {a["ad"]: a["onay_ister"] for a in d["araclar"]}
    assert araclar["dosya_tasi"] is True and araclar["hesapla"] is False and araclar["not_ekle"] is False
    assert len(araclar) == len(tum_araclar())


def test_durum_ollama_kapali(ortam):
    class KapaliLLM(MockLLM):
        def modeller(self):
            raise RuntimeError("Ollama'ya bağlanılamadı.")

    c = _istemci(uygulama_olustur(ortam["ayarlar"], KapaliLLM([])))
    d = c.get("/api/durum").json()
    assert d["ollama"]["erisilebilir"] is False and "bağlanılamadı" in d["ollama"]["hata"]


def test_durum_model_yuklu_degil(ortam):
    class LLM(MockLLM):
        def modeller(self):
            return ["llama3.1:8b"]

    c = _istemci(uygulama_olustur(ortam["ayarlar"], LLM([])))
    d = c.get("/api/durum").json()
    assert d["ollama"] == {"erisilebilir": True, "model_yuklu": False, "hata": None}


# ---------------- dosya yükleme ----------------

def test_dosya_yukleme_izinli_klasore_kopyalar(kur, ortam):
    c, _, _ = kur([])
    r = c.post("/api/yukle", files={"dosya": ("Ödev Notları.txt", "merhaba dünya".encode("utf-8"), "text/plain")})
    assert r.status_code == 200
    yol = ortam["disk"] / "Asistana_Gelenler" / "Ödev Notları.txt"
    assert r.json()["yol"] == str(yol)
    assert yol.read_text(encoding="utf-8") == "merhaba dünya"
    assert any(k["islem"] == "web:dosya_yukle" for k in islemleri_oku(ortam["ayarlar"]))


def test_dosya_yukleme_ezmez(kur, ortam):
    c, _, _ = kur([])
    c.post("/api/yukle", files={"dosya": ("a.txt", b"1")})
    r = c.post("/api/yukle", files={"dosya": ("a.txt", b"2")}).json()
    klasor = ortam["disk"] / "Asistana_Gelenler"
    assert r["ad"] == "a_1.txt"
    assert (klasor / "a.txt").read_bytes() == b"1" and (klasor / "a_1.txt").read_bytes() == b"2"


def test_dosya_yukleme_yol_kacisi_engellenir(kur, ortam):
    c, _, _ = kur([])
    r = c.post("/api/yukle", files={"dosya": ("..\\..\\Asistan\\config.yaml", b"kotu")}).json()
    assert r["ad"] == "config.yaml"
    assert (ortam["disk"] / "Asistana_Gelenler" / "config.yaml").exists()
    assert not (ortam["kok"] / "config.yaml").exists()


def test_dosya_yukleme_anahtar_ister(kur, ortam):
    c, _, _ = kur([])
    r = c.post("/api/yukle", files={"dosya": ("a.txt", b"1")}, headers={"X-Asistan-Anahtar": ""})
    assert r.status_code == 403
    assert not (ortam["disk"] / "Asistana_Gelenler").exists()


def test_dosya_yukleme_boyut_siniri(kur, ortam, monkeypatch):
    import asistan.web.sunucu as s

    monkeypatch.setattr(s, "AZAMI_YUKLEME", 10)
    c, _, _ = kur([])
    r = c.post("/api/yukle", files={"dosya": ("buyuk.bin", b"x" * 11)})
    assert r.status_code == 413
    assert not (ortam["disk"] / "Asistana_Gelenler" / "buyuk.bin").exists()
    # Yarım dosya kullanıcının klasörüne düşmez; asistanın geçici klasöründe .yarim olarak kalır (silme yok).
    assert list((ortam["kok"] / "veri" / "gecici").glob("*.yarim"))


def test_yukleme_klasoru_izinsizse_reddedilir(ortam):
    ayarlar = ayarlari_dogrula({"kok_dizin": str(ortam["kok"]), "izinli_klasorler": [str(ortam["belgeler"])],
                                "yukleme_klasoru": str(ortam["disari"])})
    app = uygulama_olustur(ayarlar, MockLLM([]))
    c = _istemci(app)
    c.headers["X-Asistan-Anahtar"] = app.state.sunucu.anahtar
    assert c.post("/api/yukle", files={"dosya": ("a.txt", b"1")}).status_code == 403
    assert list(ortam["disari"].iterdir()) == []


def test_yukle_sonra_oku_uctan_uca(kur, ortam):
    """Sürükle-bırak -> model dosya_oku ile okur -> özetler."""
    c, llm, _ = kur([])
    yol = c.post("/api/yukle", files={"dosya": ("not.txt", "Toplantı salı 14:00".encode("utf-8"))}).json()["yol"]
    llm.senaryo += [AracCagrisi("dosya_oku", {"yol": yol}), "Toplantı salı saat 14:00'te."]
    r = c.post("/api/sohbet", json={"mesaj": f"Dosya: {yol}\nBunu özetle"}).json()
    assert r["cevap"] == "Toplantı salı saat 14:00'te." and r["araclar"][0]["basarili"]


@pytest.mark.parametrize(
    "ham, beklenen",
    [
        ("rapor.docx", "rapor.docx"),
        ("C:\\Users\\x\\Masaüstü\\İş Planı.xlsx", "İş Planı.xlsx"),
        ("../../etc/passwd", "passwd"),
        ('a<b>c:d"e|f?g*.txt', "a_b_c_d_e_f_g_.txt"),
        ("CON.txt", "_CON.txt"),
        ("lpt1", "_lpt1"),
        ("...", "dosya"),
        ("", "dosya"),
        ("ad.   ", "ad"),
    ],
)
def test_dosya_adi_temizle(ham, beklenen):
    assert dosya_adi_temizle(ham) == beklenen


def test_dosya_adi_uzun_ad_kisalir_uzanti_kalir():
    ad = dosya_adi_temizle("a" * 300 + ".pdf")
    assert len(ad) == 150 and ad.endswith(".pdf")


# ---------------- geçmiş kırpma ----------------

def test_gecmisi_kirp_kullanici_mesajindan_baslar():
    mesajlar = [{"role": "system", "content": "s"}]
    for i in range(30):
        mesajlar += [{"role": "user", "content": f"u{i}"},
                     {"role": "assistant", "content": "", "tool_calls": []},
                     {"role": "tool", "content": "t"},
                     {"role": "assistant", "content": f"a{i}"}]
    k = gecmisi_kirp(mesajlar, 10)
    assert k[0]["role"] == "user" and len(k) <= 10 and k[-1]["content"] == "a29"
    assert all(m["role"] != "system" for m in k)


# ---------------- Ajan onay API'si (arayüzden bağımsız) ----------------

def test_ajan_onay_gerekli_yoksa_eski_davranis(ortam):
    kayit = AracKaydi([Arac("yaz", "yazar", lambda a: "ok", degistirir=True)])
    sonuc = Ajan(MockLLM([AracCagrisi("yaz", {}), "bitti"]), kayit, ortam["ayarlar"]).calistir("yaz")
    assert sonuc.durum == "tamam" and sonuc.arac_cagrilari[0].basarili


def test_ajan_reddetme_hata_sayacini_artirmaz(ortam):
    """Kullanıcı üst üste reddetse bile 'hata sınırı' devreye girmemeli."""
    kayit = AracKaydi([Arac("yaz", "yazar", lambda a: "ok", degistirir=True)])
    ajan = Ajan(MockLLM([AracCagrisi("yaz", {})] * 4 + ["vazgeçtim"]), kayit, ortam["ayarlar"],
                onay_gerekli=lambda a: True)
    s = ajan.calistir("yaz")
    for _ in range(4):
        assert s.durum == "onay_bekliyor"
        s = ajan.devam_et(s.bekleyen, False)
    assert s.durum == "tamam" and s.cevap == "vazgeçtim"
    assert all(not k.basarili for k in s.arac_cagrilari)


def test_ajan_onay_adim_sinirini_korur(ortam):
    kayit = AracKaydi([Arac("yaz", "yazar", lambda a: "ok", degistirir=True)])
    llm = MockLLM([AracCagrisi("yaz", {})] * 3 + ["özet"])
    ajan = Ajan(llm, kayit, ortam["ayarlar"], max_adim=3, onay_gerekli=lambda a: True)
    s = ajan.calistir("yaz")
    while s.durum == "onay_bekliyor":
        s = ajan.devam_et(s.bekleyen, True)
    assert s.durum == "adim_siniri" and s.cevap == "özet"
    assert len(s.arac_cagrilari) == 3


def test_ajan_mesaj_sirasi_ollama_bicimine_uygun(ortam):
    """assistant(tool_calls) mesajından sonra her çağrı için sırayla bir tool mesajı gelmeli."""
    kayit = AracKaydi([Arac("yaz", "yazar", lambda a, n: n, {"type": "object", "properties": {"n": {"type": "integer"}}},
                            degistirir=True),
                       Arac("oku", "okur", lambda a: "okundu")])
    llm = MockLLM([[AracCagrisi("oku", {}), AracCagrisi("yaz", {"n": 1}), AracCagrisi("oku", {})], "bitti"])
    ajan = Ajan(llm, kayit, ortam["ayarlar"], onay_gerekli=lambda a: a.degistirir)
    s = ajan.calistir("x")
    assert s.durum == "onay_bekliyor" and len(s.arac_cagrilari) == 1  # ilk 'oku' çalıştı, 'yaz'da durdu
    s = ajan.devam_et(s.bekleyen, True)
    roller = [m["role"] for m in llm.cagrilar[1]["mesajlar"]]
    assert roller == ["system", "user", "assistant", "tool", "tool", "tool"]
    assert [json.loads(m["content"])["sonuc"] for m in llm.cagrilar[1]["mesajlar"][3:]] == ["okundu", 1, "okundu"]
