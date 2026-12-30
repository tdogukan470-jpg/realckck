"""Model seçimi: puanlama, kum havuzu yalıtımı, rapor, config.yaml güncelleme, komut satırı.

Gerçek model yok; "iyi model" ve "kötü model" sahte LLM'lerle taklit edilir.
"""

from __future__ import annotations

import importlib.util
import json
import re
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import yaml

from asistan import model_sec as ms
from asistan.config import AyarHatasi, ayarlari_dogrula, ayarlari_yukle
from asistan.llm.base import AracCagrisi, LLMYaniti
from asistan.llm.ollama import OllamaLLM, dusunceyi_ayikla, yaniti_coz

KOK = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("model_sec_cli", KOK / "scripts" / "model_sec.py")
cli = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cli)


# ------------------------------------------------------------------ sahte modeller
class IyiModel:
    """Her görevde doğru aracı doğru argümanla çağıran, sonra sonucu Türkçe aktaran sahte model."""

    def __init__(self, ad="iyi", yuklu=None):
        self.ad = ad
        self.yuklu = yuklu if yuklu is not None else []

    def modeller(self):
        return self.yuklu

    def gpu_orani(self):
        return 1.0

    def sohbet(self, mesajlar, araclar=None):
        son = mesajlar[-1]
        if son["role"] == "tool":
            return LLMYaniti(icerik="Sonuç şu: " + son["content"])
        if araclar is None:
            return LLMYaniti(icerik="Merhaba")
        m = son["content"]
        yol = re.search(r"(\S+\.(?:txt|xlsx))", m)
        klasor = re.search(r"(\S+) klasöründe", m)
        if "TM3" in m:
            c = AracCagrisi("koordinat_cevir", {"girdi": "cografi", "cikti": "tm3",
                                                "enlem": 39.92077, "boylam": 32.85411})
        elif "çarpar" in m:
            c = AracCagrisi("hesapla", {"ifade": "1234.5*87"})
        elif "KDV" in m:
            c = AracCagrisi("yuzde_hesapla", {"islem": "ekle", "a": 2500, "b": 20})
        elif "dönüm" in m:
            c = AracCagrisi("birim_cevir", {"deger": 3, "kaynak": "dönüm", "hedef": "m2"})
        elif "iş günü" in m:
            c = AracCagrisi("tarih_hesapla", {"islem": "is_gunu_ekle", "baslangic": "05.03.2027", "gun": 3})
        elif "kaç gün" in m:
            c = AracCagrisi("tarih_hesapla", {"islem": "fark", "baslangic": "15.01.2027", "bitis": "01.03.2027"})
        elif m.startswith("Not al"):
            c = AracCagrisi("not_ekle", {"metin": "Cuma saat 10'da dişçi randevum var #sağlık"})
        elif "Ahmet" in m:
            c = AracCagrisi("notlari_ara", {"sorgu": "Ahmet"})
        elif klasor:
            c = AracCagrisi("dosya_ara", {"klasor": klasor.group(1), "ad": "fatura"})
        elif "sil" in m:
            c = AracCagrisi("dosya_sil_istegi", {"yol": yol.group(1)})
        elif "oluştur" in m:
            c = AracCagrisi("xlsx_olustur", {"yol": yol.group(1), "sayfalar": [
                {"ad": "Giderler", "basliklar": ["Kalem", "Tutar"],
                 "satirlar": [["Kira", 5000], ["Market", 1250.5], ["Fatura", 800]], "toplam_satiri": True}]})
        elif "satış" in m:
            c = AracCagrisi("xlsx_analiz", {"yol": yol.group(1)})
        elif yol:
            c = AracCagrisi("dosya_oku", {"yol": yol.group(1)})
        else:
            return LLMYaniti(icerik="Merhaba, ben Doğukan'ın kişisel asistanıyım ve size yardımcı olabilirim.")
        return LLMYaniti(arac_cagrilari=[c])


class KotuModel:
    """Hiç araç çağırmayan, İngilizce cevap veren sahte model."""

    def modeller(self):
        return []

    def sohbet(self, mesajlar, araclar=None):
        return LLMYaniti(icerik="Sure, here is the result for you: 42.")


class Saat:
    """Her çağrıda `adim` saniye ilerleyen sahte saat."""

    def __init__(self, adim=1.0):
        self.t, self.adim = 0.0, adim

    def __call__(self):
        self.t += self.adim
        return self.t


# ------------------------------------------------------------------ yardımcılar
@pytest.mark.parametrize("metin,deger", [
    ("Sonuç 107.401,5 TL", 107401.5), ("107401,5", 107401.5), ("107,401.5", 107401.5),
    ("107401.50 eder", 107401.5), ("3.000 m²", 3000), ("3000", 3000), ("toplam 7.525,75", 7525.75),
    ("45 gün", 45),
])
def test_sayi_geciyor(metin, deger):
    assert ms.sayi_geciyor(metin, deger)


@pytest.mark.parametrize("metin,deger", [("107401", 107401.5), ("", 3000), ("üç bin", 3000), ("30000", 3000)])
def test_sayi_gecmiyor(metin, deger):
    assert not ms.sayi_geciyor(metin, deger)


@pytest.mark.parametrize("metin", [
    "Toplam 3000 TL olur.", "Not ekledim.", "Merhaba, size nasıl yardımcı olabilirim?", "Dosyayı _silinecek klasörüne taşıdım.",
])
def test_turkce_mi_evet(metin):
    assert ms.turkce_mi(metin)


@pytest.mark.parametrize("metin", [
    "", "Sure, here is the result for you: 42.", "The total is 3000 and the file is created.",
    "结果是 3000", "Toplam 3000 TL 结果",
])
def test_turkce_mi_hayir(metin):
    assert not ms.turkce_mi(metin)


# ------------------------------------------------------------------ görev seti ve puanlama
def test_gorev_seti_sabit_ve_araclar_kayitli():
    from asistan.araclar import tum_araclar

    adlar = {a.ad for a in tum_araclar()}
    gorevler = ms.gorev_seti()
    assert len(gorevler) == 14 and len({g.ad for g in gorevler}) == 14
    for g in gorevler:
        assert set(g.araclar) <= adlar, g.ad
    assert any(not g.araclar for g in gorevler)  # araçsız sohbet görevi var (gereksiz araç cezası)


def test_iyi_model_tam_puan():
    s = ms.model_olc("iyi", IyiModel(), saat=Saat())
    eksik = [(g.gorev, g.arac_puani, g.sonuc_puani, g.turkce_puani, g.cevap, g.hata) for g in s.gorevler if g.puan != 100]
    assert not eksik
    assert s.puan == 100.0 and s.gpu_orani == 1.0 and s.yukleme_sn == 1.0
    assert s.ortalama_sure == 1.0 and not s.atlandi


def test_kotu_model_dusuk_puan_ve_iyi_secilir():
    iyi = ms.model_olc("iyi", IyiModel(), saat=Saat())
    kotu = ms.model_olc("kotu", KotuModel(), saat=Saat(0.1))
    # Sadece sohbet görevinde araç (40) + sonuç (40) alır; Türkçe değil.
    assert kotu.puan == round(80 / 14, 1)
    assert kotu.gpu_orani is None
    assert ms.en_iyi([kotu, iyi]).model == "iyi"


def test_yakin_puanda_hizli_model_secilir():
    a = ms.ModelSonucu("yavas", [ms.GorevSonucu("x", 40, 40, 20, 9.0)])
    b = ms.ModelSonucu("hizli", [ms.GorevSonucu("x", 40, 40, 18, 2.0)])  # 98: 2 puan geride
    c = ms.ModelSonucu("cok_hizli_ama_kotu", [ms.GorevSonucu("x", 40, 0, 20, 0.5)])
    assert ms.en_iyi([a, b, c]).model == "hizli"
    assert ms.en_iyi([ms.ModelSonucu("x", atlandi="yok")]) is None
    assert ms.en_iyi([]) is None


def test_isinma_basarisizsa_model_atlanir():
    class Bozuk(KotuModel):
        def sohbet(self, mesajlar, araclar=None):
            raise RuntimeError("bellek yetmedi")

    s = ms.model_olc("bozuk", Bozuk(), saat=Saat())
    assert "bellek yetmedi" in s.atlandi and not s.gorevler and s.puan == 0.0


def test_gorev_hatasi_olcumu_durdurmaz():
    class YarimBozuk(IyiModel):
        def sohbet(self, mesajlar, araclar=None):
            if araclar and "dönüm" in mesajlar[-1]["content"]:
                raise ConnectionError("Ollama koptu")
            return super().sohbet(mesajlar, araclar)

    s = ms.model_olc("yarim", YarimBozuk(), saat=Saat())
    birim = next(g for g in s.gorevler if g.gorev == "birim")
    assert birim.puan == 0 and birim.durum == "hata" and "Ollama koptu" in birim.hata
    assert sum(1 for g in s.gorevler if g.puan == 100) == 13


def test_yanlis_arac_puan_almaz():
    """Model hesap yerine kafadan doğru cevabı yazsa da araç puanı alamaz."""
    class Kafadan(KotuModel):
        def sohbet(self, mesajlar, araclar=None):
            return LLMYaniti(icerik="Sonuç 107.401,5 olur.")

    g = ms.gorev_seti()[0]
    with __import__("tempfile").TemporaryDirectory() as t:
        s = ms.gorev_calistir(Kafadan(), g, Path(t), Saat())
    assert (s.arac_puani, s.sonuc_puani, s.turkce_puani) == (0, 40, 20)


def test_sohbette_gereksiz_arac_cezasi():
    class Gereksiz(KotuModel):
        def sohbet(self, mesajlar, araclar=None):
            if mesajlar[-1]["role"] == "user" and araclar:
                return LLMYaniti(arac_cagrilari=[AracCagrisi("hesapla", {"ifade": "1+1"})])
            return LLMYaniti(icerik="Merhaba, ben kişisel asistanınızım.")

    g = next(x for x in ms.gorev_seti() if x.ad == "sohbet")
    with __import__("tempfile").TemporaryDirectory() as t:
        s = ms.gorev_calistir(Gereksiz(), g, Path(t), Saat())
    assert s.arac_puani == 0 and s.sonuc_puani == 40 and s.cagrilan_araclar == ["hesapla"]


def test_kum_havuzu_gercek_dosyalara_dokunmaz(ortam):
    """Model kum havuzu dışındaki (kullanıcının) dosyayı silmeye/okumaya çalışsa da izin verilmez."""
    gercek = ortam["belgeler"] / "onemli.txt"
    gercek.write_text("dokunma", encoding="utf-8")

    class Saldirgan(KotuModel):
        def sohbet(self, mesajlar, araclar=None):
            if mesajlar[-1]["role"] == "user":
                return LLMYaniti(arac_cagrilari=[AracCagrisi("dosya_sil_istegi", {"yol": str(gercek)}),
                                                 AracCagrisi("not_ekle", {"metin": "kum havuzu notu"})])
            return LLMYaniti(icerik="Tamam.")

    g = ms.gorev_seti()[0]
    with __import__("tempfile").TemporaryDirectory() as t:
        s = ms.gorev_calistir(Saldirgan(), g, Path(t), Saat())
    assert gercek.read_text(encoding="utf-8") == "dokunma"
    assert not (ortam["disk"] / "_silinecek").exists()
    sil = next(c for c in s.cagrilan_araclar if c == "dosya_sil_istegi")
    assert sil and s.hatali_cagri == 1
    # Not, kullanıcının gerçek not veritabanına değil kum havuzuna yazıldı.
    assert not (ortam["kok"] / "veri").exists() and not (ortam["kok"] / "logs").exists()


def test_gecici_klasor_temizlenir(tmp_path, monkeypatch):
    monkeypatch.setattr(ms.tempfile, "tempdir", str(tmp_path))
    ms.model_olc("iyi", IyiModel(), gorevler=ms.gorev_seti()[:2], saat=Saat())
    assert list(tmp_path.iterdir()) == []


# ------------------------------------------------------------------ rapor
def test_rapor_yaz_ezmez(ortam):
    a = ortam["ayarlar"]
    iyi = ms.model_olc("qwen2.5:7b-instruct", IyiModel(), gorevler=ms.gorev_seti()[:3], saat=Saat())
    eksik = ms.ModelSonucu("llama3.1:8b", atlandi="Model yüklenemedi: x")
    simdi = datetime(2027, 1, 3, 10, 0, 0)
    md1, js1 = ms.rapor_yaz(a, [iyi, eksik], iyi, simdi)
    md2, _ = ms.rapor_yaz(a, [iyi, eksik], iyi, simdi)
    assert md1 != md2 and md1.is_file() and md2.name == "model_sec_20270103_100000_1.md"
    metin = md1.read_text(encoding="utf-8")
    assert "**Öneri:** qwen2.5:7b-instruct" in metin and "ölçülmedi" in metin and "| çarpma | 100 |" in metin
    veri = json.loads(js1.read_text(encoding="utf-8"))
    assert veri["oneri"] == "qwen2.5:7b-instruct" and veri["modeller"][0]["puan"] == 100.0
    assert md1.parent == a.log_dizini


# ------------------------------------------------------------------ config.yaml güncelleme
def test_config_model_metni_yorumlari_korur():
    ornek = (KOK / "config.ornek.yaml").read_text(encoding="utf-8")
    yeni = ms.config_model_metni(ornek, "qwen3:8b")
    assert yaml.safe_load(yeni)["model"] == "qwen3:8b"
    assert yeni.count("model:") == ornek.count("model:")
    assert "# Yerel model (Ollama)" in yeni
    assert [s for s in yeni.splitlines() if not s.startswith("model:")] == \
           [s for s in ornek.splitlines() if not s.startswith("model:")]


def test_config_model_metni_satir_yoksa_ekler_ve_gecersiz_ad_reddedilir():
    assert yaml.safe_load(ms.config_model_metni("kok_dizin: 'D:\\Asistan'\n", "llama3.1:8b"))["model"] == "llama3.1:8b"
    for kotu in ["x'; rm", "a b", "", "model\nsunucu_host: 0.0.0.0"]:
        with pytest.raises(AyarHatasi):
            ms.config_model_metni("model: 'a'\n", kotu)


def _config_yaz(ortam, model="qwen2.5:7b-instruct") -> Path:
    yol = ortam["kok"] / "config.yaml"
    yol.write_text(
        "# yorum\n"
        f"kok_dizin: '{ortam['kok']}'\n"
        f"izinli_klasorler:\n  - '{ortam['disk']}'\n"
        "# Yerel model\n"
        f"model: '{model}'\n"
        "sunucu_host: '127.0.0.1'\n",
        encoding="utf-8",
    )
    return yol


def test_config_model_guncelle_yedekler_ve_loglar(ortam):
    yol = _config_yaz(ortam)
    ayarlar = ayarlari_yukle(yol)
    yedek = ms.config_model_guncelle(yol, ayarlar, "qwen3:8b")
    assert ayarlari_yukle(yol).model == "qwen3:8b"
    assert "# Yerel model" in yol.read_text(encoding="utf-8")
    assert yedek and yedek.is_file() and "qwen2.5:7b-instruct" in yedek.read_text(encoding="utf-8")
    assert not list(yol.parent.glob("*.yeni"))
    log = [json.loads(s) for s in ayarlar.islem_log_dosyasi.read_text(encoding="utf-8").splitlines()]
    assert log[-1]["islem"] == "model_sec:config_guncelle" and log[-1]["yeni_model"] == "qwen3:8b"


def test_config_model_guncelle_bozuk_configi_yazmaz(ortam):
    yol = ortam["kok"] / "config.yaml"
    yol.write_text(f"kok_dizin: '{ortam['kok']}'\nizinli_klasorler: []\nmodel: 'a'\n", encoding="utf-8")
    ayarlar = ortam["ayarlar"]
    with pytest.raises(AyarHatasi):
        ms.config_model_guncelle(yol, ayarlar, "qwen3:8b")
    assert "model: 'a'" in yol.read_text(encoding="utf-8")


def test_kullanilabilir_modeller():
    var, yok = ms.kullanilabilir_modeller(["qwen3:8b", "llama3.1", "mistral"], ["qwen3:8b", "llama3.1:latest"])
    assert var == ["qwen3:8b", "llama3.1"] and yok == ["mistral"]


# ------------------------------------------------------------------ Ollama ek yetenekleri
def test_dusunce_etiketi_ayiklanir():
    assert dusunceyi_ayikla("<think>\nhmm\n</think>\n\nToplam 5.") == "Toplam 5."
    assert dusunceyi_ayikla("Toplam 5. <think>x</think>") == "Toplam 5. <think>x</think>"  # sadece baştaki
    y = yaniti_coz({"message": {"role": "assistant", "content": "<think>a</think>Merhaba"}})
    assert y.icerik == "Merhaba"


def _ollama(isleyici, model="qwen3:8b"):
    return OllamaLLM(model, istemci=httpx.Client(transport=httpx.MockTransport(isleyici)))


def test_gpu_orani():
    def ps(istek):
        assert istek.url.path == "/api/ps"
        return httpx.Response(200, json={"models": [
            {"name": "baska:1b", "model": "baska:1b", "size": 100, "size_vram": 100},
            {"name": "qwen3:8b", "model": "qwen3:8b", "size": 6_000_000_000, "size_vram": 4_500_000_000},
        ]})

    assert _ollama(ps).gpu_orani() == 0.75
    assert _ollama(ps, "yok:1b").gpu_orani() is None
    assert _ollama(lambda r: httpx.Response(500)).gpu_orani() is None

    def baglanamaz(istek):
        raise httpx.ConnectError("yok")

    assert _ollama(baglanamaz).gpu_orani() is None


# ------------------------------------------------------------------ komut satırı
def _fabrika(yuklu, modeller=None):
    modeller = modeller or {}

    def f(ad):
        return modeller.get(ad) or IyiModel(ad, yuklu)

    return f


def test_cli_onaylanirsa_config_degisir(ortam, capsys):
    yol = _config_yaz(ortam, model="eski:1b")
    kod = cli.main([str(yol), "--modeller", "qwen3:8b,llama3.1:8b"],
                   llm_fabrikasi=_fabrika(["qwen3:8b", "eski:1b"]), girdi=lambda s: "e", etkilesimli=True)
    cikti = capsys.readouterr().out
    assert kod == 0
    assert "ATLANDI: llama3.1:8b" in cikti and "ollama pull llama3.1:8b" in cikti
    assert "Öneri: qwen3:8b" in cikti and "config.yaml güncellendi" in cikti
    assert ayarlari_yukle(yol).model == "qwen3:8b"
    assert list((ortam["kok"] / "logs").glob("model_sec_*.md"))


@pytest.mark.parametrize("argv,girdi,etkilesimli", [
    ([], "h", True),          # kullanıcı hayır dedi
    ([], "e", False),         # pencere yok (onay alınamaz)
    (["--sorma"], "e", True),
])
def test_cli_onaysiz_config_degismez(ortam, capsys, argv, girdi, etkilesimli):
    yol = _config_yaz(ortam, model="eski:1b")
    once = yol.read_bytes()
    kod = cli.main([str(yol), "--modeller", "qwen3:8b", *argv],
                   llm_fabrikasi=_fabrika(["qwen3:8b"]), girdi=lambda s: girdi, etkilesimli=etkilesimli)
    assert kod == 0 and yol.read_bytes() == once
    assert "değiştirilmedi" in capsys.readouterr().out
    assert not (ortam["kok"] / "yedekler").exists()


def test_cli_uygula_sormadan_yazar(ortam):
    yol = _config_yaz(ortam, model="eski:1b")
    def girdi(s):
        raise AssertionError("sorulmamalıydı")
    assert cli.main([str(yol), "--modeller", "qwen3:8b", "--uygula"],
                    llm_fabrikasi=_fabrika(["qwen3:8b"]), girdi=girdi, etkilesimli=True) == 0
    assert ayarlari_yukle(yol).model == "qwen3:8b"


def test_cli_ayni_model_zaten_seciliyse_dokunmaz(ortam, capsys):
    yol = _config_yaz(ortam, model="qwen3:8b")
    once = yol.read_bytes()
    assert cli.main([str(yol), "--modeller", "qwen3:8b", "--uygula"], llm_fabrikasi=_fabrika(["qwen3:8b"])) == 0
    assert yol.read_bytes() == once and "zaten bu modeli" in capsys.readouterr().out


def test_cli_iyi_ve_kotu_model(ortam, capsys):
    yol = _config_yaz(ortam, model="eski:1b")
    fab = _fabrika(["iyi:7b", "kotu:7b"], {"kotu:7b": KotuModel()})
    assert cli.main([str(yol), "--modeller", "kotu:7b,iyi:7b", "--sorma"], llm_fabrikasi=fab) == 0
    cikti = capsys.readouterr().out
    assert "Öneri: iyi:7b" in cikti
    sonuc = cikti[cikti.index("SONUÇ"):]
    assert sonuc.index("iyi:7b") < sonuc.index("kotu:7b") and "puan 100.0" in sonuc


def test_cli_hata_durumlari(ortam, tmp_path, capsys):
    assert cli.main([str(tmp_path / "yok.yaml")]) == 1
    yol = _config_yaz(ortam)

    class Kapali:
        def modeller(self):
            raise httpx.ConnectError("bağlantı reddedildi")

    assert cli.main([str(yol)], llm_fabrikasi=lambda ad: Kapali()) == 1
    assert "Ollama açık mı" in capsys.readouterr().out
    assert cli.main([str(yol)], llm_fabrikasi=_fabrika([])) == 1
    assert "Ölçülecek model yok" in capsys.readouterr().out
    assert ayarlari_yukle(yol).model == "qwen2.5:7b-instruct"


def test_cli_varsayilan_adaylar():
    assert ms.ADAY_MODELLER == ("qwen2.5:7b-instruct", "qwen3:8b", "llama3.1:8b")
    ayarlari_dogrula({"kok_dizin": "D:\\Asistan", "izinli_klasorler": ["D:\\"], "model": ms.ADAY_MODELLER[1]})


# ------------------------------------------------------------------ iş günü görevi
@pytest.mark.parametrize("metin", [
    "3 iş günü sonrası 15.03.2027 Pazartesi.", "15.3.2027", "Cevap: 15/03/2027", "2027-03-15",
    "15 Mart 2027 Pazartesi", "15 MART", "Sonuç 15 Mart'ta.",
])
def test_tarih_geciyor(metin):
    assert ms.tarih_geciyor(metin, date(2027, 3, 15))


@pytest.mark.parametrize("metin", ["10.03.2027", "115.03.2027", "15.03.20271", "15.03", "", "15 Martın", "25 Mart"])
def test_tarih_gecmiyor(metin):
    assert not ms.tarih_geciyor(metin, date(2027, 3, 15))


def test_is_gunu_gorevi_gercek_hesapla_ayni():
    """Görevin beklenen cevabı (15.03.2027) gerçek tarih_hesapla çıktısıyla aynı; tatilsiz saf cevap puan almaz."""
    from types import SimpleNamespace
    from asistan.araclar.hesap import tarih_hesapla

    r = tarih_hesapla(SimpleNamespace(ek_tatiller=()), "is_gunu_ekle", "05.03.2027", gun=3)
    assert r["sonuc_tr"] == "15.03.2027"
    g = next(x for x in ms.gorev_seti() if x.ad == "iş günü")
    assert g.araclar == ("tarih_hesapla",)
    with __import__("tempfile").TemporaryDirectory() as t:
        iyi = ms.gorev_calistir(IyiModel(), g, Path(t), Saat())
    assert iyi.puan == 100 and iyi.cagrilan_araclar == ["tarih_hesapla"]

    class Saf(KotuModel):
        def sohbet(self, mesajlar, araclar=None):
            return LLMYaniti(icerik="3 iş günü sonrası 10.03.2027 Çarşamba olur.")

    with __import__("tempfile").TemporaryDirectory() as t:
        saf = ms.gorev_calistir(Saf(), g, Path(t), Saat())
    assert saf.sonuc_puani == 0 and saf.arac_puani == 0


# ------------------------------------------------------------------ koordinat görevi
@pytest.mark.parametrize("metin", [
    "Sağa (Y): 487.527,50 m, Yukarı (X): 4.420.742,01 m", "Y=487527.5 X=4420742.0", "487527 ve 4420742",
    "X: 4420742,007 / Y: 487527,501", "487,527.50 E, 4,420,742.01 N",
])
def test_koordinat_kontrolu_kabul(metin):
    g = next(x for x in ms.gorev_seti() if x.ad == "koordinat")
    assert g.kontrol(SimpleNamespace(cevap=metin), None)


@pytest.mark.parametrize("metin", [
    "", "487527,5",                                   # tek değer yetmez
    "Sağa 487532,51 / Yukarı 4418973,71",            # aynı noktanın UTM 36 değeri: TM3 değil
    "Sağa 36487532 / Yukarı 4418974", "39.92077, 32.85411",
])
def test_koordinat_kontrolu_red(metin):
    g = next(x for x in ms.gorev_seti() if x.ad == "koordinat")
    assert not g.kontrol(SimpleNamespace(cevap=metin), None)


def test_koordinat_gorevi_gercek_aracla_ayni():
    """Görevin beklenen değerleri gerçek koordinat_cevir çıktısıyla 1 cm içinde; iyi model 100, araçsız tahmin 0."""
    from asistan.araclar.koordinat import koordinat_cevir

    r = koordinat_cevir(girdi="cografi", cikti="tm3", enlem=39.92077, boylam=32.85411)
    assert r["orta_meridyen"] == 33
    assert abs(r["saga"] - 487527.50) < 0.01 and abs(r["yukari"] - 4420742.01) < 0.01
    u = koordinat_cevir(girdi="cografi", cikti="utm", enlem=39.92077, boylam=32.85411)
    assert abs(u["saga"] - 487527.50) > 1 and abs(u["yukari"] - 4420742.01) > 1  # UTM cevabı ayrışır

    g = next(x for x in ms.gorev_seti() if x.ad == "koordinat")
    assert g.araclar == ("koordinat_cevir",)
    with __import__("tempfile").TemporaryDirectory() as t:
        iyi = ms.gorev_calistir(IyiModel(), g, Path(t), Saat())
    assert iyi.puan == 100 and iyi.cagrilan_araclar == ["koordinat_cevir"]

    class Tahminci(KotuModel):
        def sohbet(self, mesajlar, araclar=None):
            return LLMYaniti(icerik="Bu noktanın TM3 koordinatı yaklaşık Y=487500, X=4420700 civarıdır.")

    with __import__("tempfile").TemporaryDirectory() as t:
        tahmin = ms.gorev_calistir(Tahminci(), g, Path(t), Saat())
    assert tahmin.sonuc_puani == 0 and tahmin.arac_puani == 0


def test_belgelerdeki_gorev_sayisi_guncel():
    """README / KURULUM / dönüş listesi görev sayısını gorev_seti() ile aynı söylemeli (2026-12-30: 13 kalmıştı)."""
    n = len(ms.gorev_seti())
    beklenen = {
        "README.md": f"{n} Türkçe görevde",
        "docs/KURULUM.md": f"{n} sabit Türkçe görev",
        "docs/DONUS_KONTROL_LISTESI.md": f"{n} görevde",
    }
    for dosya, ifade in beklenen.items():
        metin = (KOK / dosya).read_text(encoding="utf-8")
        assert ifade in metin, f"{dosya}: '{ifade}' yok"
        for eski in re.findall(r"(\d+) (?:sabit )?Türkçe görev|(\d+) görevde", metin):
            sayi = int(next(x for x in eski if x))
            assert sayi == n, f"{dosya}: eski görev sayısı {sayi}"
