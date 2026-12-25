"""Ollama model klasoru secenegi (OLLAMA_MODELS): kurulum_yardimci.py ollama_klasor + kur.bat statik denetim.

setx / taskkill / gercek Ollama bulutta calistirilamaz: Windows PC'de TEST EDILMEDI.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

KOK = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("kurulum_yardimci_ok", KOK / "scripts" / "kurulum_yardimci.py")
ky = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ky)

GB = 1024 ** 3


def _bos(miktar):
    return lambda yol: miktar


def _hic(_ad):
    return None


def _sahte_modeller(kok: Path, bloblar=(("sha256-aaa", 3000), ("sha256-bbb", 5000))) -> Path:
    """Ollama klasor duzeni: blobs/ + manifests/registry.ollama.ai/library/<model>/<etiket>."""
    (kok / "blobs").mkdir(parents=True)
    for ad, boyut in bloblar:
        (kok / "blobs" / ad).write_bytes(b"x" * boyut)
    m = kok / "manifests" / "registry.ollama.ai" / "library" / "qwen2.5"
    m.mkdir(parents=True)
    (m / "7b-instruct").write_text(json.dumps({"layers": [a for a, _ in bloblar]}), encoding="utf-8")
    return kok


# ------------------------------------------------------------------ karar
def test_ayarli_degilse_ve_hedef_baska_surucudeyse_sorar(tmp_path):
    ortam = {"USERPROFILE": "C:\\Users\\dogukan"}
    d = ky.model_klasoru_durumu(Path("D:\\Asistan"), ortam=ortam, kullanici_degeri=_hic, bos_alan=_bos(50 * GB))
    assert d["karar"] == "sor"
    assert d["onerilen"] == Path("D:\\Asistan") / "ollama_modeller"
    assert d["c_dolu"] is False


def test_c_dolu_isaretlenir(tmp_path):
    ortam = {"USERPROFILE": "C:\\Users\\dogukan"}
    d = ky.model_klasoru_durumu(Path("D:\\Asistan"), ortam=ortam, kullanici_degeri=_hic, bos_alan=_bos(8 * GB))
    assert d["karar"] == "sor" and d["c_dolu"] is True


def test_ortamda_ayarliysa_sormaz():
    ortam = {"USERPROFILE": "C:\\Users\\d", "OLLAMA_MODELS": "E:\\modeller"}
    d = ky.model_klasoru_durumu(Path("D:\\Asistan"), ortam=ortam, kullanici_degeri=_hic, bos_alan=_bos(1))
    assert d["karar"] == "ayarli" and str(d["mevcut"]) == "E:\\modeller"


def test_kayit_defterinde_ayarliysa_sormaz():
    """Onceki kur.bat setx yapti ama bu pencere eski ortamla acildi: kayit defterinden okunur."""
    ortam = {"USERPROFILE": "C:\\Users\\d"}
    d = ky.model_klasoru_durumu(Path("D:\\Asistan"), ortam=ortam,
                                kullanici_degeri=lambda ad: "D:\\Asistan\\ollama_modeller", bos_alan=_bos(1))
    assert d["karar"] == "ayarli"


def test_bos_deger_ayarli_sayilmaz():
    ortam = {"USERPROFILE": "C:\\Users\\d", "OLLAMA_MODELS": "   "}
    d = ky.model_klasoru_durumu(Path("D:\\Asistan"), ortam=ortam, kullanici_degeri=_hic, bos_alan=_bos(1))
    assert d["karar"] == "sor"


def test_hedef_c_ise_gerek_yok():
    ortam = {"USERPROFILE": "C:\\Users\\d"}
    d = ky.model_klasoru_durumu(Path("c:\\Asistan"), ortam=ortam, kullanici_degeri=_hic, bos_alan=_bos(1))
    assert d["karar"] == "gerek_yok"


def test_eski_model_algilanir(tmp_path):
    profil = tmp_path / "profil"
    _sahte_modeller(profil / ".ollama" / "models")
    d = ky.model_klasoru_durumu(tmp_path / "Asistan", ortam={"USERPROFILE": str(profil)},
                                kullanici_degeri=_hic, bos_alan=_bos(1))
    assert d["eski_model_var"] is True
    bos_profil = tmp_path / "bos"
    (bos_profil / ".ollama" / "models" / "manifests").mkdir(parents=True)
    d = ky.model_klasoru_durumu(tmp_path / "Asistan", ortam={"USERPROFILE": str(bos_profil)},
                                kullanici_degeri=_hic, bos_alan=_bos(1))
    assert d["eski_model_var"] is False


# ------------------------------------------------------------------ hazirla
def test_hazirla_klasor_olusturur_ve_loglar(tmp_path):
    hedef = tmp_path / "Asistan"
    klasor = ky.model_klasoru_hazirla(hedef)
    assert klasor == hedef / "ollama_modeller" and klasor.is_dir()
    satir = json.loads((hedef / "logs" / "islem_gecmisi.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert satir["islem"] == "ollama_model_klasoru" and satir["klasor"] == str(klasor)


def test_hazirla_var_olan_klasore_dokunmaz(tmp_path):
    hedef = tmp_path / "Asistan"
    (hedef / "ollama_modeller" / "blobs").mkdir(parents=True)
    (hedef / "ollama_modeller" / "blobs" / "x").write_bytes(b"123")
    ky.model_klasoru_hazirla(hedef)
    assert (hedef / "ollama_modeller" / "blobs" / "x").read_bytes() == b"123"


def test_hazirla_dosya_varsa_hata(tmp_path):
    hedef = tmp_path / "Asistan"
    hedef.mkdir()
    (hedef / "ollama_modeller").write_text("dosya", encoding="utf-8")
    with pytest.raises(ky.KurulumHatasi):
        ky.model_klasoru_hazirla(hedef)
    assert (hedef / "ollama_modeller").read_text(encoding="utf-8") == "dosya"


def test_kurulum_model_klasorunu_korur(tmp_path):
    assert "ollama_modeller" in ky.KORUNANLAR


# ------------------------------------------------------------------ kopyala
def _anlik(kok: Path) -> dict:
    return {str(p.relative_to(kok)): (p.stat().st_size, p.stat().st_mtime_ns, p.read_bytes())
            for p in sorted(kok.rglob("*")) if p.is_file()}


def test_kopyalama_eskiye_dokunmaz_ve_her_seyi_kopyalar(tmp_path):
    eski = _sahte_modeller(tmp_path / "eski")
    once = _anlik(eski)
    yeni = tmp_path / "yeni"
    s = ky.modelleri_kopyala(eski, yeni, yaz=lambda m: None, bos_alan=_bos(100 * GB))
    manifest = sum(p.stat().st_size for p in (eski / "manifests").rglob("*") if p.is_file())
    assert s["kopyalanan"] == 3 and s["bayt"] == 3000 + 5000 + manifest
    assert _anlik(eski) == once  # kaynak aynen duruyor
    for goreli, (boyut, _, icerik) in once.items():
        assert (yeni / goreli).read_bytes() == icerik
    assert not list(yeni.rglob("*.kopyalaniyor"))


def test_kopyalama_tekrar_calisinca_kaldigi_yerden_devam(tmp_path):
    eski = _sahte_modeller(tmp_path / "eski")
    yeni = tmp_path / "yeni"
    # Yarida kalmis kopya: bir blob tam, biri eksik, manifest yok, artik gecici dosya var
    (yeni / "blobs").mkdir(parents=True)
    (yeni / "blobs" / "sha256-aaa").write_bytes(b"x" * 3000)
    (yeni / "blobs" / "sha256-bbb").write_bytes(b"x" * 10)
    (yeni / "blobs" / "sha256-bbb.kopyalaniyor").write_bytes(b"x" * 7)
    mesajlar = []
    s = ky.modelleri_kopyala(eski, yeni, yaz=mesajlar.append, bos_alan=_bos(100 * GB))
    assert s["kopyalanan"] == 2  # bbb + manifest; aaa atlandi
    assert (yeni / "blobs" / "sha256-bbb").stat().st_size == 5000
    s2 = ky.modelleri_kopyala(eski, yeni, yaz=mesajlar.append, bos_alan=_bos(100 * GB))
    assert s2["kopyalanan"] == 0


def test_kopyalama_once_bloblar_sonra_manifest(tmp_path, monkeypatch):
    eski = _sahte_modeller(tmp_path / "eski")
    sira = []
    gercek = ky.shutil.copyfile
    monkeypatch.setattr(ky.shutil, "copyfile", lambda k, h: (sira.append(Path(k).relative_to(eski).parts[0]), gercek(k, h))[1])
    ky.modelleri_kopyala(eski, tmp_path / "yeni", yaz=lambda m: None, bos_alan=_bos(100 * GB))
    assert sira == ["blobs", "blobs", "manifests"]


def test_kopyalama_yer_yoksa_hicbir_sey_yazmaz(tmp_path):
    eski = _sahte_modeller(tmp_path / "eski")
    yeni = tmp_path / "yeni"
    with pytest.raises(ky.KurulumHatasi, match="yer yok"):
        ky.modelleri_kopyala(eski, yeni, yaz=lambda m: None, bos_alan=_bos(GB))  # 1 GB pay gerekli
    assert not yeni.exists()


def test_kopyalama_yarim_indirmeyi_ve_symlinki_atlar(tmp_path):
    eski = _sahte_modeller(tmp_path / "eski")
    (eski / "blobs" / "sha256-ccc-partial").write_bytes(b"y" * 100)
    disari = tmp_path / "gizli.txt"
    disari.write_text("gizli", encoding="utf-8")
    try:
        (eski / "blobs" / "baglanti").symlink_to(disari)
    except OSError:
        pytest.skip("symlink olusturulamadi")
    yeni = tmp_path / "yeni"
    ky.modelleri_kopyala(eski, yeni, yaz=lambda m: None, bos_alan=_bos(100 * GB))
    assert not (yeni / "blobs" / "sha256-ccc-partial").exists()
    assert not (yeni / "blobs" / "baglanti").exists()


def test_kopyalama_ayni_ya_da_ic_ice_klasoru_reddeder(tmp_path):
    eski = _sahte_modeller(tmp_path / "eski")
    for hedef in (eski, eski / "blobs" / "ic", tmp_path):
        with pytest.raises(ky.KurulumHatasi):
            ky.modelleri_kopyala(eski, hedef, yaz=lambda m: None, bos_alan=_bos(100 * GB))


def test_kopyalama_model_yoksa_hata(tmp_path):
    (tmp_path / "eski").mkdir()
    with pytest.raises(ky.KurulumHatasi, match="model yok"):
        ky.modelleri_kopyala(tmp_path / "eski", tmp_path / "yeni", yaz=lambda m: None)


def test_kopyalama_turkce_ve_boslukulu_yol(tmp_path):
    eski = _sahte_modeller(tmp_path / "Kullanıcılar" / "Doğukan Şık" / ".ollama" / "models")
    yeni = tmp_path / "Yeni Klasör" / "ollama_modeller"
    s = ky.modelleri_kopyala(eski, yeni, yaz=lambda m: None, bos_alan=_bos(100 * GB))
    assert s["kopyalanan"] == 3


# ------------------------------------------------------------------ komut satiri
def test_komut_durum_ve_atla_kodu(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ky, "_kullanici_ortam_degeri", _hic)
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "profil"))
    monkeypatch.delenv("OLLAMA_MODELS", raising=False)
    # Linux'ta surucu harfi yok -> "sor" (0)
    assert ky.main(["ollama_klasor", "durum", "--hedef", str(tmp_path / "A")]) == 0
    monkeypatch.setenv("OLLAMA_MODELS", str(tmp_path / "m"))
    assert ky.main(["ollama_klasor", "durum", "--hedef", str(tmp_path / "A")]) == ky.ATLA_KODU
    assert "zaten ayarlı" in capsys.readouterr().out


def test_komut_durum_sor(monkeypatch, capsys):
    monkeypatch.setattr(ky, "_kullanici_ortam_degeri", _hic)
    monkeypatch.setattr(ky, "_bos_alan", _bos(9 * GB))
    monkeypatch.setenv("USERPROFILE", "C:\\Users\\d")
    monkeypatch.delenv("OLLAMA_MODELS", raising=False)
    # varsayilan arguman degerleri tanimlanirken baglandi: durum fonksiyonunu sarmalayip enjekte et
    gercek = ky.model_klasoru_durumu
    monkeypatch.setattr(ky, "model_klasoru_durumu",
                        lambda h: gercek(h, kullanici_degeri=_hic, bos_alan=_bos(9 * GB)))
    assert ky.main(["ollama_klasor", "durum", "--hedef", "D:\\Asistan"]) == 0
    cikti = capsys.readouterr().out
    assert "15 GB'tan az" in cikti and "ollama_modeller" in cikti


def test_komut_hazirla_eski_kopyala(tmp_path, monkeypatch, capsys):
    profil = tmp_path / "profil"
    eski = _sahte_modeller(profil / ".ollama" / "models")
    monkeypatch.setenv("USERPROFILE", str(profil))
    hedef = tmp_path / "Asistan"
    assert ky.main(["ollama_klasor", "hazirla", "--hedef", str(hedef)]) == 0
    assert ky.main(["ollama_klasor", "eski", "--hedef", str(hedef)]) == 0
    assert ky.main(["ollama_klasor", "kopyala", "--hedef", str(hedef)]) == 0
    assert (hedef / "ollama_modeller" / "blobs" / "sha256-bbb").stat().st_size == 5000
    assert (eski / "blobs" / "sha256-bbb").stat().st_size == 5000
    loglar = [json.loads(s)["islem"] for s in (hedef / "logs" / "islem_gecmisi.jsonl").read_text(encoding="utf-8").splitlines()]
    assert loglar == ["ollama_model_klasoru", "ollama_model_kopyala"]
    assert "Eski klasöre dokunulmadı" in capsys.readouterr().out


def test_komut_eski_model_yoksa_atla(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "bos"))
    assert ky.main(["ollama_klasor", "eski", "--hedef", str(tmp_path / "A")]) == ky.ATLA_KODU


def test_komut_kopyala_hata_kodu(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "bos"))
    assert ky.main(["ollama_klasor", "kopyala", "--hedef", str(tmp_path / "A")]) == 2
    assert "[HATA]" in capsys.readouterr().out


# ------------------------------------------------------------------ kontrol satiri
def test_kontrol_satiri():
    d, baslik, ayrinti = ky.model_klasoru_kontrol(ortam={"OLLAMA_MODELS": "D:\\Asistan\\ollama_modeller"},
                                                   kullanici_degeri=_hic, bos_alan=_bos(100 * GB))
    assert d == "TAMAM" and "OLLAMA_MODELS" in ayrinti and "100,0 GB" in ayrinti
    d, _, ayrinti = ky.model_klasoru_kontrol(ortam={"USERPROFILE": "C:\\Users\\d"}, kullanici_degeri=_hic,
                                             bos_alan=_bos(2 * GB))
    assert d == "UYARI" and "varsayılanı" in ayrinti


# ------------------------------------------------------------------ kur.bat statik
def _kur_bat() -> str:
    return (KOK / "kur.bat").read_text(encoding="ascii")


def test_kur_bat_model_klasoru_akisi():
    metin = _kur_bat()
    # Ollama acilmadan ve model indirilmeden ONCE sorulur
    assert metin.index("call :model_klasoru") < metin.index('start "Ollama"') < metin.index('pull %MODEL%')
    blok = metin[metin.index("\n:model_klasoru\n"):metin.index("\n:ollama_bul\n")]
    assert "ollama_klasor durum" in blok and "if errorlevel 10 goto mk_pencere" in blok
    assert re.search(r'setx OLLAMA_MODELS "%MKLASOR%"', blok)
    assert 'set "OLLAMA_MODELS=%MKLASOR%"' in blok  # bu pencerede acilacak Ollama da gorsun
    # setx'ten once klasor hazirlanir, kopyalama setx'ten sonra
    assert blok.index("hazirla") < blok.index("setx") < blok.index("kopyala --hedef")
    # her hata kurulumu durdurmaz: blokta 'goto hata' yok
    assert "goto hata" not in blok
    # kullaniciya iki kez sorulur (klasor, kopya); /m metinleri E/H
    assert blok.count("choice /c EH") == 2


def test_kur_bat_setx_sadece_ollama_models():
    for satir in _kur_bat().splitlines():
        if satir.strip().lower().startswith("setx"):
            assert satir.strip().startswith("setx OLLAMA_MODELS "), satir


def test_kur_bat_taskkill_sadece_ollama():
    for satir in _kur_bat().splitlines():
        if "taskkill" in satir.lower() and not satir.lower().startswith(("rem", "echo")):
            assert re.search(r'/im ("ollama app\.exe"|ollama\.exe)', satir), satir


# ------------------------------------------------------------------ deger (eski ortamli pencere)
def test_model_klasoru_degeri_once_surec_sonra_kayit_defteri():
    assert ky.model_klasoru_degeri(ortam={"OLLAMA_MODELS": " D:\\Asistan\\ollama_modeller "},
                                   kullanici_degeri=lambda ad: "E:\\baska") == "D:\\Asistan\\ollama_modeller"
    # pencerede yok, setx ile kayit defterinde var
    assert ky.model_klasoru_degeri(ortam={}, kullanici_degeri=lambda ad: "D:\\Asistan\\ollama_modeller") \
        == "D:\\Asistan\\ollama_modeller"
    assert ky.model_klasoru_degeri(ortam={}, kullanici_degeri=_hic) is None
    # cmd'de guvenle set edilemeyecek degerler okunmaz
    assert ky.model_klasoru_degeri(ortam={}, kullanici_degeri=lambda ad: 'D:\\a"b') is None
    assert ky.model_klasoru_degeri(ortam={}, kullanici_degeri=lambda ad: "D:\\a\nb") is None


def test_deger_komutu_sadece_degeri_yazar(monkeypatch, capsys):
    monkeypatch.setenv("OLLAMA_MODELS", "D:\\Asistan\\ollama_modeller")
    assert ky.main(["ollama_klasor", "deger", "--hedef", "D:\\Asistan"]) == 0
    assert capsys.readouterr().out == "D:\\Asistan\\ollama_modeller\n"
    monkeypatch.delenv("OLLAMA_MODELS")
    monkeypatch.setattr(ky, "_kullanici_ortam_degeri", _hic)
    assert ky.main(["ollama_klasor", "deger", "--hedef", "D:\\Asistan"]) == 0
    assert capsys.readouterr().out == ""


def test_kur_bat_ayarli_degeri_pencereye_yazar():
    metin = _kur_bat()
    blok = metin[metin.index("\n:mk_pencere\n"):metin.index("\n:ollama_bul\n")]
    # pencerede zaten varsa dokunma; yoksa yardimcinin tek satirlik ciktisini set et
    assert blok.index("if defined OLLAMA_MODELS exit /b 0") < blok.index("for /f")
    assert re.search(r'for /f "usebackq delims=" %%v in \(`call "\.venv\\Scripts\\python\.exe" '
                     r'scripts\\kurulum_yardimci\.py ollama_klasor deger --hedef "%HEDEF%"`\) '
                     r'do set "OLLAMA_MODELS=%%v"', blok)
    assert "setx" not in blok  # burada kalici bir sey degismez
    # Ollama bu degerle (call :model_klasoru sonrasinda) baslatilir
    assert metin.index("call :model_klasoru") < metin.index('start "Ollama"')
