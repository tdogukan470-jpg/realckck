"""Akış (stream) yanıtı: süzgeç, Ollama NDJSON istemcisi, ajan olayları, belge_ozetle ilerlemesi,
web /api/sohbet_akis ve /api/onay_akis. Gerçek Ollama ve gerçek modelle PC'de test EDİLMEDİ
(Ollama akışı httpx.MockTransport ile belgelerdeki biçimde taklit edildi)."""

from __future__ import annotations

import json
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from asistan.ajan import Ajan
from asistan.araclar import AracKaydi, tum_araclar
from asistan.islem_log import islemleri_oku
from asistan.llm import AracCagrisi, LLMYaniti, MockLLM, OllamaLLM
from asistan.llm.akis import AkisSuzgeci, akis_destekler
from asistan.llm.ollama import OllamaHatasi
from asistan.web import uygulama_olustur
from pdf_yardimci import pdf_yaz

HOST = "127.0.0.1:8765"


def _suz(parcalar: list[str]) -> str:
    cikti: list[str] = []
    s = AkisSuzgeci(cikti.append)
    for p in parcalar:
        s.ekle(p)
    s.bitir()
    return "".join(cikti)


# ------------------------------------------------------------------ süzgeç

def test_suzgec_duz_metni_aynen_gecirir():
    assert _suz(["Mer", "haba, ", "nasılsın?"]) == "Merhaba, nasılsın?"


def test_suzgec_dusunceyi_atar_parcali_etikette_de():
    assert _suz(["<thi", "nk>gizli düşü", "nce</th", "ink>\n\nCevap: 42"]) == "Cevap: 42"


@pytest.mark.parametrize("parcalar", [
    ['{"name": "dosya_ara", ', '"arguments": {}}'],
    ["``", "`json\n{\"name\": 1}\n```"],
    ["<tool", "_call>{}</tool_call>"],
    ["  [", "{\"name\": \"x\"}]"],
    ["<think>a</think>", '{"name": "x"}'],
])
def test_suzgec_metin_olarak_yazilmis_arac_cagrisini_gostermez(parcalar):
    assert _suz(parcalar) == ""


def test_suzgec_kisa_kararsiz_metni_bitirince_gosterir():
    assert _suz(["<"]) == "<"  # bir işaretin başı olabilirdi; akış bitince düz metin sayılır
    assert _suz(["`a"]) == "`a"
    assert _suz(["Ok"]) == "Ok"


def test_suzgec_dusunce_kapanmazsa_hic_gostermez():
    assert _suz(["<think>uzun uzun düşünüyor"]) == ""


def test_akis_destekler():
    class Eski:
        def sohbet(self, mesajlar, araclar=None):
            return LLMYaniti("x")

    assert akis_destekler(MockLLM([])) and not akis_destekler(Eski()) and not akis_destekler(object())


# ------------------------------------------------------------------ MockLLM

def test_mock_parca_parca_verir_ve_tam_yaniti_dondurur():
    parcalar: list[str] = []
    llm = MockLLM(["Merhaba dünya"], akis_parca=5)
    y = llm.sohbet([], None, akis=parcalar.append)
    assert parcalar == ["Merha", "ba dü", "nya"] and y.icerik == "Merhaba dünya"
    assert llm.cagrilar[0]["akis"] is True


# ------------------------------------------------------------------ Ollama akışı

def _ndjson(*satirlar) -> bytes:
    return "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in satirlar).encode("utf-8")


def _ollama(govde: bytes, kod: int = 200, istekler: list | None = None) -> OllamaLLM:
    def isleyici(req: httpx.Request) -> httpx.Response:
        if istekler is not None:
            istekler.append(json.loads(req.content))
        return httpx.Response(kod, content=govde, headers={"content-type": "application/x-ndjson"})

    return OllamaLLM("qwen2.5:7b", istemci=httpx.Client(transport=httpx.MockTransport(isleyici)))


def test_ollama_akis_metin_parcalari_ve_sayaclar():
    istekler: list = []
    llm = _ollama(_ndjson(
        {"message": {"role": "assistant", "content": "Bugün "}, "done": False},
        {"message": {"role": "assistant", "content": "hava "}, "done": False},
        {"message": {"role": "assistant", "content": "güzel."}, "done": False},
        {"message": {"role": "assistant", "content": ""}, "done": True,
         "prompt_eval_count": 812, "eval_count": 9, "total_duration": 2_500_000_000},
    ), istekler=istekler)
    parcalar: list[str] = []
    y = llm.sohbet([{"role": "user", "content": "hava?"}], None, akis=parcalar.append)
    assert "".join(parcalar) == "Bugün hava güzel." and len(parcalar) == 3
    assert y.icerik == "Bugün hava güzel." and y.arac_cagrilari == []
    assert y.olcum == {"prompt_eval_count": 812, "eval_count": 9, "sure_sn": 2.5, "num_ctx": 8192}
    assert istekler[0]["stream"] is True


def test_ollama_akis_arac_cagrisi_ve_dusunce():
    llm = _ollama(_ndjson(
        {"message": {"content": "<think>dosya lazım</think>"}, "done": False},
        {"message": {"content": "", "tool_calls": [
            {"function": {"name": "dosya_ara", "arguments": {"desen": "*.pdf"}}}]}, "done": False},
        {"message": {"content": ""}, "done": True},
    ))
    parcalar: list[str] = []
    y = llm.sohbet([], [{"type": "function"}], akis=parcalar.append)
    assert parcalar == []
    assert y.icerik == "" and y.arac_cagrilari[0].ad == "dosya_ara"
    assert y.arac_cagrilari[0].argumanlar == {"desen": "*.pdf"}


def test_ollama_akissiz_istek_hala_stream_false():
    istekler: list = []

    def isleyici(req):
        istekler.append(json.loads(req.content))
        return httpx.Response(200, json={"message": {"content": "tamam"}, "done": True})

    llm = OllamaLLM("m", istemci=httpx.Client(transport=httpx.MockTransport(isleyici)))
    assert llm.sohbet([], None).icerik == "tamam" and istekler[0]["stream"] is False


def test_ollama_akis_hata_satiri_ve_404():
    llm = _ollama(_ndjson({"message": {"content": "ya"}, "done": False}, {"error": "bellek yetmedi"}))
    with pytest.raises(OllamaHatasi, match="bellek yetmedi"):
        llm.sohbet([], None, akis=lambda p: None)
    llm = _ollama(b'{"error": "model not found"}', kod=404)
    with pytest.raises(OllamaHatasi, match="ollama pull qwen2.5:7b"):
        llm.sohbet([], None, akis=lambda p: None)
    llm = _ollama(b"bozuk satir\n")
    with pytest.raises(OllamaHatasi, match="JSON olmayan"):
        llm.sohbet([], None, akis=lambda p: None)


def test_ollama_akis_baglanti_yok():
    def isleyici(req):
        raise httpx.ConnectError("yok")

    llm = OllamaLLM("m", istemci=httpx.Client(transport=httpx.MockTransport(isleyici)))
    with pytest.raises(OllamaHatasi, match="bağlanılamadı"):
        llm.sohbet([], None, akis=lambda p: None)


# ------------------------------------------------------------------ ajan olayları

def test_ajan_olaylari_sirasi_ve_sonuc_ayni(ortam):
    (ortam["belgeler"] / "a.txt").write_text("içerik", encoding="utf-8")
    senaryo = [AracCagrisi("dosya_listele", {"yol": str(ortam["belgeler"])}), "Bir dosya var: a.txt"]
    olaylar: list[dict] = []
    s1 = Ajan(MockLLM(list(senaryo)), AracKaydi(tum_araclar()), ortam["ayarlar"]).calistir(
        "listele", olay=olaylar.append)
    s2 = Ajan(MockLLM(list(senaryo)), AracKaydi(tum_araclar()), ortam["ayarlar"]).calistir("listele")
    assert s1.cevap == s2.cevap == "Bir dosya var: a.txt" and s1.mesajlar == s2.mesajlar
    turler = [o["tur"] for o in olaylar]
    assert turler[:3] == ["adim", "arac_basladi", "arac_bitti"] and turler[3] == "adim"
    assert "".join(o["parca"] for o in olaylar if o["tur"] == "metin") == "Bir dosya var: a.txt"
    assert olaylar[2] == {"tur": "arac_bitti", "ad": "dosya_listele", "basarili": True}
    kayit = [k for k in islemleri_oku(ortam["ayarlar"]) if k["islem"] == "llm_cagrisi"]
    assert [k.get("akis") for k in kayit] == [True, True, None, None]  # ilk ajan akışlı, ikincisi değil


def test_ajan_dinleyici_hatasi_isi_durdurmaz(ortam):
    def bozuk(o):
        raise RuntimeError("tarayıcı gitti")

    s = Ajan(MockLLM(["Selam"]), AracKaydi(tum_araclar()), ortam["ayarlar"]).calistir("hey", olay=bozuk)
    assert s.cevap == "Selam" and s.durum == "tamam"


def test_ajan_akissiz_eski_model_ile_olay_verir_ama_metin_parcasi_yok(ortam):
    class Eski:
        def sohbet(self, mesajlar, araclar=None):
            return LLMYaniti("eski model")

    olaylar: list[dict] = []
    a = Ajan(Eski(), AracKaydi(tum_araclar()), ortam["ayarlar"])
    assert a.calistir("x", olay=olaylar.append).cevap == "eski model"
    assert [o["tur"] for o in olaylar] == ["adim"]
    assert a._olay is None  # dinleyici çağrıdan sonra bırakıldı


def test_model_ilerleme_parametresi_veremez(ortam):
    f = ortam["belgeler"] / "a.txt"
    f.write_text("x", encoding="utf-8")
    llm = MockLLM([AracCagrisi("belge_ozetle", {"yol": str(f), "ilerleme": "x"}), "Tamam."])
    s = Ajan(llm, AracKaydi(tum_araclar()), ortam["ayarlar"]).calistir("özetle", olay=lambda o: None)
    assert "bilinmeyen parametre 'ilerleme'" in s.arac_cagrilari[0].hata


def _pdf(yol, n):
    return pdf_yaz(yol, [[f"ISARET-{i:02d}"] + [f"Sayfa {i} satir {j}: rapor metni devam ediyor, olcum."
                                                 for j in range(14)] for i in range(1, n + 1)])


def _ozet_modeli(son="Rapor özeti hazır."):
    def yanit(mesajlar, araclar):
        if araclar is not None:
            return son
        return "- Gorulen: " + " ".join(sorted(set(re.findall(r"ISARET-\d\d", mesajlar[1]["content"]))))
    return yanit


def test_belge_ozetle_ilerleme_olaylari_ve_ic_cagrilar_akmaz(ortam):
    pdf = _pdf(ortam["belgeler"] / "rapor.pdf", 30)
    llm = MockLLM([AracCagrisi("belge_ozetle", {"yol": str(pdf)})] + [_ozet_modeli()] * 60)
    olaylar: list[dict] = []
    s = Ajan(llm, AracKaydi(tum_araclar()), ortam["ayarlar"]).calistir("özetle", olay=olaylar.append)
    assert s.durum == "tamam" and s.cevap == "Rapor özeti hazır."
    ilerleme = [o["metin"] for o in olaylar if o["tur"] == "ilerleme"]
    n = s.arac_cagrilari[0].sonuc["parca_sayisi"]
    assert n > 1
    assert [m for m in ilerleme if "Bölüm" in m] == [
        m for m in ilerleme if re.search(r"Bölüm \d+/%d" % n, m)] and len([m for m in ilerleme if "Bölüm" in m]) == n
    assert ilerleme[0].startswith("rapor.pdf özetleniyor: Bölüm 1/") and ilerleme[-1] == "rapor.pdf: son özet yazılıyor"
    # İç özet çağrıları ekrana akmaz: metin parçaları sadece ajanın son cevabı.
    assert "".join(o["parca"] for o in olaylar if o["tur"] == "metin") == "Rapor özeti hazır."
    assert [c["akis"] for c in llm.cagrilar if c["araclar"] is None] == [False] * s.arac_cagrilari[0].sonuc["model_cagrisi"]


def test_belge_ozetle_ilerlemesiz_dogrudan_cagri_degismedi(ortam):
    from asistan.araclar.belge import belge_ozetle

    f = ortam["belgeler"] / "k.txt"
    f.write_text("kısa metin", encoding="utf-8")
    sonuc = belge_ozetle(ortam["ayarlar"], MockLLM(["- özet"]), str(f))
    assert sonuc["ozet"] == "- özet" and sonuc["model_cagrisi"] == 1


# ------------------------------------------------------------------ web

@pytest.fixture
def kur(ortam):
    def _kur(senaryo):
        llm = MockLLM(senaryo)
        app = uygulama_olustur(ortam["ayarlar"], llm)
        c = TestClient(app, base_url=f"http://{HOST}")
        c.headers["X-Asistan-Anahtar"] = app.state.sunucu.anahtar
        return c, llm, app

    return _kur


def _olaylar(r) -> list[dict]:
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(s) for s in r.text.splitlines() if s.strip()]


def test_web_sohbet_akis_parcalar_ve_son_yanit(kur):
    c, llm, _ = kur(["Merhaba Doğukan, nasıl yardımcı olabilirim?"])
    olaylar = _olaylar(c.post("/api/sohbet_akis", json={"mesaj": "selam"}))
    assert olaylar[0] == {"tur": "adim", "no": 1}
    assert "".join(o["parca"] for o in olaylar if o["tur"] == "metin") == "Merhaba Doğukan, nasıl yardımcı olabilirim?"
    assert sum(o["tur"] == "metin" for o in olaylar) > 3
    son = olaylar[-1]
    assert son["tur"] == "son" and son["yanit"]["cevap"] == "Merhaba Doğukan, nasıl yardımcı olabilirim?"
    assert son["yanit"]["durum"] == "tamam"
    # Kaydedildi: sayfa yenilenince aynı akış gelir.
    akis = c.post("/api/sohbet_ac", json={"sohbet_id": son["yanit"]["sohbet_id"]}).json()["akis"]
    assert [o["tur"] for o in akis] == ["kullanici", "asistan"]


def test_web_akis_onay_akisi_ve_gecersiz_onay(kur, ortam):
    kaynak = ortam["belgeler"] / "a.txt"
    kaynak.write_text("x", encoding="utf-8")
    hedef = ortam["belgeler"] / "Arsiv"
    hedef.mkdir()
    c, _, _ = kur([AracCagrisi("dosya_tasi", {"kaynak": str(kaynak), "hedef": str(hedef)}), "Taşıdım."])
    olaylar = _olaylar(c.post("/api/sohbet_akis", json={"mesaj": "taşı"}))
    yanit = olaylar[-1]["yanit"]
    assert yanit["durum"] == "onay_bekliyor" and kaynak.exists()
    assert not any(o["tur"] == "arac_basladi" for o in olaylar)  # onaysız çalışmadı
    gecersiz = _olaylar(c.post("/api/onay_akis", json={"sohbet_id": yanit["sohbet_id"], "onay_id": "yanlis", "onay": True}))
    assert gecersiz == [{"tur": "hata", "kod": 409, "mesaj": gecersiz[0]["mesaj"]}] and kaynak.exists()
    olaylar = _olaylar(c.post("/api/onay_akis", json={
        "sohbet_id": yanit["sohbet_id"], "onay_id": yanit["onay"]["onay_id"], "onay": True}))
    basla = [o for o in olaylar if o["tur"] == "arac_basladi"]
    assert basla == [{"tur": "arac_basladi", "ad": "dosya_tasi", "etiket": basla[0]["etiket"]}] and basla[0]["etiket"]
    assert olaylar[-1]["yanit"]["cevap"] == "Taşıdım." and (hedef / "a.txt").exists()


def test_web_akis_anahtarsiz_reddedilir(kur):
    c, llm, _ = kur(["x"])
    assert c.post("/api/sohbet_akis", json={"mesaj": "selam"}, headers={"X-Asistan-Anahtar": "yanlis"}).status_code == 403
    r = c.post("/api/sohbet_akis", json={"mesaj": "x"}, headers={"Origin": "http://kotu.site"})
    assert r.status_code == 403 and llm.cagrilar == []


def test_web_akis_model_hatasi_son_yanitta(ortam):
    class Bozuk:
        def sohbet(self, mesajlar, araclar=None, akis=None):
            if akis:
                akis("yarı")
            raise OllamaHatasi("Ollama'ya bağlanılamadı.")

    app = uygulama_olustur(ortam["ayarlar"], Bozuk())
    c = TestClient(app, base_url=f"http://{HOST}")
    c.headers["X-Asistan-Anahtar"] = app.state.sunucu.anahtar
    olaylar = _olaylar(c.post("/api/sohbet_akis", json={"mesaj": "selam"}))
    assert olaylar[-1]["tur"] == "son" and olaylar[-1]["yanit"]["durum"] == "model_hatasi"
    assert "bağlanılamadı" in olaylar[-1]["yanit"]["cevap"]
    # Sunucu ayakta, sıradaki istek de cevaplanıyor (kilit bırakıldı).
    assert _olaylar(c.post("/api/sohbet_akis", json={"mesaj": "tekrar"}))[-1]["tur"] == "son"


def test_web_akis_belge_ilerleme_etiketli(kur, ortam):
    pdf = _pdf(ortam["belgeler"] / "r.pdf", 12)
    c, _, _ = kur([AracCagrisi("belge_ozetle", {"yol": str(pdf)})] + [_ozet_modeli("Özet: 12 sayfa.")] * 30)
    olaylar = _olaylar(c.post("/api/sohbet_akis", json={"mesaj": "özetle"}))
    ilerleme = [o for o in olaylar if o["tur"] == "ilerleme"]
    assert ilerleme and all(o["ad"] == "belge_ozetle" and o["etiket"] for o in ilerleme)
    assert any("Bölüm 1/" in o["metin"] for o in ilerleme)
    assert olaylar[-1]["yanit"]["cevap"] == "Özet: 12 sayfa."


def test_sayfa_akis_ucunu_kullanir(kur):
    c, _, _ = kur([])
    html = c.get("/").text
    assert '"/api/sohbet_akis"' in html and '"/api/onay_akis"' in html and "getReader" in html
    assert "innerHTML" not in html


def test_config_akis_yanit_kapali_metin_parcasi_yok_ilerleme_var(ortam):
    from asistan.config import AyarHatasi, ayarlari_dogrula

    ham = {"kok_dizin": str(ortam["kok"]), "izinli_klasorler": [str(ortam["disk"])]}
    assert ayarlari_dogrula(ham).akis_yanit is True
    with pytest.raises(AyarHatasi, match="akis_yanit"):
        ayarlari_dogrula({**ham, "akis_yanit": "evet"})
    ayarlar = ayarlari_dogrula({**ham, "akis_yanit": False})
    (ortam["belgeler"] / "a.txt").write_text("x", encoding="utf-8")
    llm = MockLLM([AracCagrisi("dosya_listele", {"yol": str(ortam["belgeler"])}), "Tamam, bir dosya var."])
    app = uygulama_olustur(ayarlar, llm)
    c = TestClient(app, base_url=f"http://{HOST}")
    c.headers["X-Asistan-Anahtar"] = app.state.sunucu.anahtar
    olaylar = _olaylar(c.post("/api/sohbet_akis", json={"mesaj": "listele"}))
    turler = [o["tur"] for o in olaylar]
    assert "metin" not in turler and "arac_basladi" in turler
    assert olaylar[-1]["yanit"]["cevap"] == "Tamam, bir dosya var."
    assert all(c_["akis"] is False for c_ in llm.cagrilar)


def test_ornek_config_akis_anahtari_gecerli():
    import yaml
    from pathlib import Path

    ham = yaml.safe_load((Path(__file__).parent.parent / "config.ornek.yaml").read_text(encoding="utf-8"))
    assert ham["akis_yanit"] is True
