from pathlib import Path

import pytest

from asistan.config import AyarHatasi, ayarlari_dogrula, ayarlari_yukle

KOK_DIZIN = Path(__file__).resolve().parent.parent


def _temel(**ek):
    d = {"kok_dizin": "/x/Asistan", "izinli_klasorler": ["/x"]}
    d.update(ek)
    return d


def test_ornek_config_gecerli():
    a = ayarlari_yukle(KOK_DIZIN / "config.ornek.yaml")
    assert a.sunucu_host == "127.0.0.1"
    assert a.sunucu_port == 8765
    assert str(a.kok_dizin) == "D:\\Asistan"
    assert [str(p) for p in a.izinli_klasorler] == ["D:\\"]
    assert a.kok_dizin in a.yasakli_klasorler


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "localhost", "::"])
def test_sunucu_sadece_127(host):
    with pytest.raises(AyarHatasi):
        ayarlari_dogrula(_temel(sunucu_host=host))


@pytest.mark.parametrize("url", ["http://api.ornek.com:11434", "http://10.0.0.2:11434"])
def test_ollama_uzak_adres_reddedilir(url):
    with pytest.raises(AyarHatasi):
        ayarlari_dogrula(_temel(ollama_url=url))


def test_ollama_localhost_kabul():
    assert ayarlari_dogrula(_temel(ollama_url="http://localhost:11434")).ollama_url


@pytest.mark.parametrize(
    "eksik",
    [
        {"kok_dizin": None},
        {"izinli_klasorler": []},
        {"izinli_klasorler": [""]},
        {"sunucu_port": 80},
        {"sunucu_port": "8765"},
        {"model": ""},
    ],
)
def test_gecersiz_degerler(eksik):
    with pytest.raises(AyarHatasi):
        ayarlari_dogrula(_temel(**eksik))


def test_tek_string_izinli_klasor_liste_olur():
    a = ayarlari_dogrula(_temel(izinli_klasorler="/x"))
    assert a.izinli_klasorler == (Path("/x"),)


def test_bom_ve_turkce_karakter(tmp_path):
    # Windows Not Defteri UTF-8 BOM ile kaydedebilir; Türkçe klasör adları korunmalı.
    yol = tmp_path / "config.yaml"
    icerik = "kok_dizin: 'D:\\Asistan'\nizinli_klasorler:\n  - 'D:\\Belgeler\\Şantiye Ölçümleri'\n"
    yol.write_bytes(b"\xef\xbb\xbf" + icerik.encode("utf-8"))
    a = ayarlari_yukle(yol)
    assert str(a.izinli_klasorler[0]) == "D:\\Belgeler\\Şantiye Ölçümleri"


def test_dosya_yok(tmp_path):
    with pytest.raises(AyarHatasi):
        ayarlari_yukle(tmp_path / "yok.yaml")


def test_bozuk_yaml(tmp_path):
    yol = tmp_path / "config.yaml"
    yol.write_text("kok_dizin: [bozuk", encoding="utf-8")
    with pytest.raises(AyarHatasi):
        ayarlari_yukle(yol)
