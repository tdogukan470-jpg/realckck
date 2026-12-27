"""scripts/kurulum_yardimci.py ve .bat/.ps1 dosyalarinin statik denetimi.

.bat ve .ps1 bulutta (Linux) CALISTIRILAMAZ; burada sadece metin olarak denetlenir.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest
import yaml

KOK = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("kurulum_yardimci", KOK / "scripts" / "kurulum_yardimci.py")
ky = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ky)

SIMDI = datetime(2026, 12, 13, 10, 0, 0)


def _sahte_repo(yer: Path) -> Path:
    """Gercek repodan kucuk bir kopya: asistan paketi + config.ornek.yaml + bat'ler."""
    (yer / "asistan").mkdir(parents=True)
    (yer / "asistan" / "__init__.py").write_text("", encoding="utf-8")
    (yer / "asistan" / "modul.py").write_text("X = 1\n", encoding="utf-8")
    (yer / "asistan" / "__pycache__").mkdir()
    (yer / "asistan" / "__pycache__" / "modul.cpython-313.pyc").write_bytes(b"\0")
    (yer / "scripts").mkdir()
    (yer / "scripts" / "a.py").write_text("print('ş')\n", encoding="utf-8")
    (yer / "config.ornek.yaml").write_text((KOK / "config.ornek.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    (yer / "requirements.txt").write_text("PyYAML\n", encoding="utf-8")
    (yer / "baslat.bat").write_bytes(b"@echo off\r\n")
    # Kaynakta bulunsa bile kopyalanmamasi gerekenler:
    (yer / "config.yaml").write_text("gelistirici: ayari\n", encoding="utf-8")
    (yer / ".git").mkdir()
    (yer / ".git" / "HEAD").write_text("ref", encoding="utf-8")
    return yer


# ------------------------------------------------------------ kopyalama
def test_ilk_kurulum_kopyalar_ve_onbellegi_atlar(tmp_path):
    kaynak = _sahte_repo(tmp_path / "repo")
    hedef = tmp_path / "Asistan"
    s = ky.kodu_kopyala(kaynak, hedef, SIMDI)
    assert (hedef / "asistan" / "modul.py").read_text(encoding="utf-8") == "X = 1\n"
    assert (hedef / "scripts" / "a.py").read_text(encoding="utf-8") == "print('ş')\n"
    assert (hedef / "baslat.bat").read_bytes() == b"@echo off\r\n"  # CRLF bozulmaz (ikili kopya)
    assert not (hedef / "asistan" / "__pycache__").exists()
    assert not (hedef / ".git").exists()
    assert not (hedef / "config.yaml").exists()  # kaynaktaki config.yaml kopyalanmaz
    assert s["yeni"] == s["kopyalandi"] and s["guncellendi"] == 0 and s["yedek_klasoru"] is None
    for klasor in ("veri", "logs", "yedekler"):
        assert (hedef / klasor).is_dir()
    log = [json.loads(x) for x in (hedef / "logs" / "islem_gecmisi.jsonl").read_text(encoding="utf-8").splitlines()]
    assert log[-1]["islem"] == "kurulum:kopyala" and log[-1]["basarili"] is True


def test_guncelleme_degisen_dosyayi_once_yedekler(tmp_path):
    kaynak = _sahte_repo(tmp_path / "repo")
    hedef = tmp_path / "Asistan"
    ky.kodu_kopyala(kaynak, hedef, SIMDI)
    (kaynak / "asistan" / "modul.py").write_text("X = 2\n", encoding="utf-8")
    (kaynak / "asistan" / "yeni.py").write_text("Y = 1\n", encoding="utf-8")
    s = ky.kodu_kopyala(kaynak, hedef, SIMDI)
    assert s["guncellendi"] == 1 and s["yeni"] == 1
    assert (hedef / "asistan" / "modul.py").read_text(encoding="utf-8") == "X = 2\n"
    yedek = Path(s["yedek_klasoru"])
    assert yedek.parent == hedef / "yedekler"
    assert (yedek / "asistan" / "modul.py").read_text(encoding="utf-8") == "X = 1\n"
    # Ayni saniyede ikinci guncelleme: yedek klasoru ezilmez.
    (kaynak / "asistan" / "modul.py").write_text("X = 3\n", encoding="utf-8")
    s2 = ky.kodu_kopyala(kaynak, hedef, SIMDI)
    assert Path(s2["yedek_klasoru"]) != yedek
    assert (yedek / "asistan" / "modul.py").read_text(encoding="utf-8") == "X = 1\n"
    assert (Path(s2["yedek_klasoru"]) / "asistan" / "modul.py").read_text(encoding="utf-8") == "X = 2\n"


def test_guncelleme_kullanici_verisine_ve_eski_dosyalara_dokunmaz(tmp_path):
    kaynak = _sahte_repo(tmp_path / "repo")
    hedef = tmp_path / "Asistan"
    ky.kodu_kopyala(kaynak, hedef, SIMDI)
    (hedef / "config.yaml").write_text("benim: ayarim\n", encoding="utf-8")
    (hedef / "veri" / "notlar.db").write_bytes(b"veri")
    (hedef / "asistan" / "eski_modul.py").write_text("eski\n", encoding="utf-8")
    ky.kodu_kopyala(kaynak, hedef, SIMDI)
    assert (hedef / "config.yaml").read_text(encoding="utf-8") == "benim: ayarim\n"
    assert (hedef / "veri" / "notlar.db").read_bytes() == b"veri"
    assert (hedef / "asistan" / "eski_modul.py").exists()  # silme yok


def test_ayni_dosya_tekrar_yazilmaz(tmp_path):
    kaynak = _sahte_repo(tmp_path / "repo")
    hedef = tmp_path / "Asistan"
    ky.kodu_kopyala(kaynak, hedef, SIMDI)
    s = ky.kodu_kopyala(kaynak, hedef, SIMDI)
    assert s["kopyalandi"] == 0 and s["yedek_klasoru"] is None
    assert not any((hedef / "yedekler").iterdir())


def test_kaynak_hedef_ayni_ise_kopyalamaz(tmp_path):
    kaynak = _sahte_repo(tmp_path / "repo")
    s = ky.kodu_kopyala(kaynak, kaynak, SIMDI)
    assert s["kopyalandi"] == 0 and "atlandı" in s["not"]


def test_hedef_kaynagin_icinde_olamaz(tmp_path):
    kaynak = _sahte_repo(tmp_path / "repo")
    with pytest.raises(ky.KurulumHatasi):
        ky.kodu_kopyala(kaynak, kaynak / "ic", SIMDI)


def test_asistan_kodu_olmayan_kaynak_reddedilir(tmp_path):
    (tmp_path / "bos").mkdir()
    with pytest.raises(ky.KurulumHatasi, match="asistan kodu yok"):
        ky.kodu_kopyala(tmp_path / "bos", tmp_path / "Asistan", SIMDI)


def test_symlink_izlenmez(tmp_path):
    kaynak = _sahte_repo(tmp_path / "repo")
    disari = tmp_path / "gizli"
    disari.mkdir()
    (disari / "sir.txt").write_text("sir", encoding="utf-8")
    try:
        (kaynak / "asistan" / "baglanti").symlink_to(disari, target_is_directory=True)
    except OSError:
        pytest.skip("symlink olusturulamadi")
    hedef = tmp_path / "Asistan"
    ky.kodu_kopyala(kaynak, hedef, SIMDI)
    assert not (hedef / "asistan" / "baglanti").exists()


def test_gercek_repo_kopyalanabilir(tmp_path):
    """Gercek repo kopyalanir; kopyada kur.bat, baslat.bat, ps1 ve testler bulunur."""
    hedef = tmp_path / "Asistan"
    s = ky.kodu_kopyala(KOK, hedef, SIMDI)
    assert s["kopyalandi"] > 30
    for ad in ("kur.bat", "baslat.bat", "scripts/kisayol_olustur.ps1", "scripts/kurulum_yardimci.py",
               "asistan/web/static/index.html", "requirements.txt", "config.ornek.yaml", "tests/conftest.py"):
        assert (hedef / ad).is_file(), ad
    assert not list(hedef.rglob("__pycache__"))
    assert not (hedef / "config.yaml").exists()


# ------------------------------------------------------------ config.yaml
def test_izinli_klasor_d_surucusu():
    assert ky.varsayilan_izinli_klasorler(r"D:\Asistan") == ["D:\\"]
    assert ky.varsayilan_izinli_klasorler(r"e:\Asistan") == ["E:\\"]


def test_izinli_klasor_c_surucusunde_tum_disk_acilmaz():
    izinli = ky.varsayilan_izinli_klasorler(r"C:\Asistan", r"C:\Users\Doğukan")
    assert izinli == [r"C:\Users\Doğukan\Documents", r"C:\Users\Doğukan\Desktop", r"C:\Users\Doğukan\Downloads"]
    assert "C:\\" not in izinli


def test_config_metni_yorumlari_korur_ve_gecerli_yaml():
    ornek = (KOK / "config.ornek.yaml").read_text(encoding="utf-8")
    metin = ky.config_metni(ornek, r"C:\Asistan", [r"C:\Users\Doğukan\Belgeler", "C:\\Users\\O'Neil\\Desktop"])
    ham = yaml.safe_load(metin)
    assert ham["kok_dizin"] == r"C:\Asistan"
    assert ham["izinli_klasorler"] == [r"C:\Users\Doğukan\Belgeler", "C:\\Users\\O'Neil\\Desktop"]
    assert ham["sunucu_host"] == "127.0.0.1" and ham["onaysiz_araclar"] == ["not_ekle", "not_guncelle", "not_arsivle"]
    assert "# Dosya araçlarının çalışabileceği klasörler" in metin  # yorumlar duruyor
    assert "'D:\\'" not in metin  # eski liste tamamen degisti
    # Asistanin kendi dogrulamasindan da gecer
    sys.path.insert(0, str(KOK))
    from asistan.config import ayarlari_dogrula

    a = ayarlari_dogrula(ham)
    assert a.sunucu_host == "127.0.0.1" and len(a.izinli_klasorler) == 2


def test_config_metni_d_surucusu_ornekle_ayni():
    ornek = (KOK / "config.ornek.yaml").read_text(encoding="utf-8")
    assert ky.config_metni(ornek, r"D:\Asistan", ["D:\\"]) == ornek


def test_config_olustur_ezmez(tmp_path):
    kaynak = _sahte_repo(tmp_path / "repo")
    hedef = tmp_path / "Asistan"
    ky.kodu_kopyala(kaynak, hedef, SIMDI)
    olustu, yol = ky.config_olustur(hedef, [str(tmp_path)])
    assert olustu and yaml.safe_load(yol.read_text(encoding="utf-8"))["kok_dizin"] == str(hedef)
    yol.write_text("degistirdim: evet\n", encoding="utf-8")
    olustu2, _ = ky.config_olustur(hedef, [str(tmp_path)])
    assert not olustu2
    assert yol.read_text(encoding="utf-8") == "degistirdim: evet\n"


def test_config_olustur_bom_li_ornegi_okur(tmp_path):
    (tmp_path / "config.ornek.yaml").write_text(
        (KOK / "config.ornek.yaml").read_text(encoding="utf-8"), encoding="utf-8-sig"
    )
    olustu, yol = ky.config_olustur(tmp_path, [str(tmp_path)])
    assert olustu and not yol.read_bytes().startswith(b"\xef\xbb\xbf")
    assert yaml.safe_load(yol.read_text(encoding="utf-8"))["izinli_klasorler"] == [str(tmp_path)]


# ------------------------------------------------------------ komut satiri
def test_komut_kur_ve_model(tmp_path, capsys):
    kaynak = _sahte_repo(tmp_path / "repo")
    hedef = tmp_path / "Asistan"
    assert ky.main(["kur", "--kaynak", str(kaynak), "--hedef", str(hedef)]) == 0
    cikti = capsys.readouterr().out
    assert "[TAMAM] Kod kopyalandı" in cikti and "Ayar dosyası oluşturuldu" in cikti
    assert ky.main(["model", str(hedef / "config.yaml")]) == 0
    assert capsys.readouterr().out.strip() == "qwen2.5:7b-instruct"
    # ikinci kez: config korunur
    assert ky.main(["kur", "--kaynak", str(kaynak), "--hedef", str(hedef)]) == 0
    assert "korundu" in capsys.readouterr().out


def test_komut_hata_kodu(tmp_path, capsys):
    (tmp_path / "bos").mkdir()
    assert ky.main(["kur", "--kaynak", str(tmp_path / "bos"), "--hedef", str(tmp_path / "A")]) == 2
    assert "[HATA]" in capsys.readouterr().out


def test_kur_komutu_sadece_standart_kutuphane_ile_calisir(tmp_path):
    """kur.bat bunu venv yokken sistem Python'uyla calistirir: PyYAML vb. olmadan calismali (-S -I)."""
    kaynak = _sahte_repo(tmp_path / "repo")
    hedef = tmp_path / "Asistan"
    r = subprocess.run(
        [sys.executable, "-I", "-S", str(KOK / "scripts" / "kurulum_yardimci.py"), "kur",
         "--kaynak", str(kaynak), "--hedef", str(hedef)],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert (hedef / "config.yaml").is_file()


def test_python_surum_kontrolu():
    assert ky.python_uygun((3, 11)) and ky.python_uygun((3, 13, 1))
    assert not ky.python_uygun((3, 10)) and not ky.python_uygun((2, 7))


# ------------------------------------------------------------ kontrol
class _SahteLLM:
    def __init__(self, modeller=None, hata=None):
        self._m, self._h = modeller or [], hata

    def modeller(self):
        if self._h:
            raise self._h
        return self._m


def _kurulu(tmp_path) -> Path:
    hedef = tmp_path / "Asistan"
    ky.kodu_kopyala(_sahte_repo(tmp_path / "repo"), hedef, SIMDI)
    izinli = tmp_path / "Belgeler"
    izinli.mkdir()
    ky.config_olustur(hedef, [str(izinli), str(tmp_path / "yok")])
    return hedef / "config.yaml"


def test_kontrol_her_sey_tamam(tmp_path):
    sonuc = ky.kontrol_et(_kurulu(tmp_path), _SahteLLM(["qwen2.5:7b-instruct"]))
    durumlar = {b: d for d, b, _ in sonuc if b != "İzinli klasör"}
    assert set(durumlar.values()) == {"TAMAM"}, sonuc
    assert ("UYARI", "İzinli klasör") in {(d, b) for d, b, _ in sonuc}  # olmayan klasor uyarisi


def test_kontrol_model_eksik_ve_ollama_kapali(tmp_path):
    config = _kurulu(tmp_path)
    sonuc = ky.kontrol_et(config, _SahteLLM(["llama3.1:8b"]))
    assert any(d == "HATA" and b == "Model" and "ollama pull" in a for d, b, a in sonuc)
    sonuc = ky.kontrol_et(config, _SahteLLM(hata=ConnectionError("yok")))
    assert any(d == "HATA" and b == "Ollama" for d, b, _ in sonuc)


def test_kontrol_bozuk_config(tmp_path):
    config = _kurulu(tmp_path)
    config.write_text("kok_dizin: 'x'\nizinli_klasorler: ['y']\nsunucu_host: '0.0.0.0'\n", encoding="utf-8")
    sonuc = ky.kontrol_et(config, _SahteLLM())
    assert any(d == "HATA" and b == "config.yaml" and "127.0.0.1" in a for d, b, a in sonuc)


def test_kontrol_gercek_ollama_istemcisi_baglanamayinca_hata(tmp_path):
    """llm verilmezse gercek OllamaLLM kullanilir; bulutta Ollama yok -> HATA (cokmez)."""
    config = _kurulu(tmp_path)
    metin = config.read_text(encoding="utf-8").replace("11434", "1")  # kimsenin dinlemedigi port
    config.write_text(metin, encoding="utf-8")
    sonuc = ky.kontrol_et(config)
    assert any(d == "HATA" and b == "Ollama" for d, b, _ in sonuc)


# ------------------------------------------------------------ silme yok
def test_yardimcida_silme_cagrisi_yok():
    agac = ast.parse((KOK / "scripts" / "kurulum_yardimci.py").read_text(encoding="utf-8"))
    yasak = {"remove", "unlink", "rmdir", "rmtree", "removedirs"}
    for dugum in ast.walk(agac):
        if isinstance(dugum, ast.Attribute):
            assert dugum.attr not in yasak, dugum.attr
        if isinstance(dugum, ast.Name):
            assert dugum.id not in yasak, dugum.id


# ------------------------------------------------------------ .bat / .ps1 statik denetim
BAT_DOSYALARI = ["kur.bat", "baslat.bat", "model_sec.bat"]
PS_DOSYALARI = ["scripts/kisayol_olustur.ps1"]


@pytest.mark.parametrize("ad", BAT_DOSYALARI + PS_DOSYALARI)
def test_windows_betikleri_ascii_ve_crlf(ad):
    veri = (KOK / ad).read_bytes()
    veri.decode("ascii")  # cmd/PowerShell 5.1 kod sayfasi sorunu olmasin
    assert b"\r\n" in veri
    assert b"\n" not in veri.replace(b"\r\n", b""), "LF-only satir var"


@pytest.mark.parametrize("ad", BAT_DOSYALARI)
def test_bat_silme_komutu_icermez(ad):
    for satir in (KOK / ad).read_text(encoding="ascii").splitlines():
        kod = satir.strip().lower()
        if kod.startswith(("rem ", "echo", "::")):
            continue
        assert not re.search(r"(^|[\s&|(])(del|erase|rd|rmdir|format)(\s|$)", kod), satir


def test_bat_etiketleri_tanimli():
    for ad in BAT_DOSYALARI:
        metin = (KOK / ad).read_text(encoding="ascii")
        tanimli = {m.lower() for m in re.findall(r"(?m)^:(\w+)", metin)}
        kullanilan = {m.lower() for m in re.findall(r"(?i)\b(?:goto|call)\s+:?(\w+)", metin)}
        kullanilan -= {"eof"}
        assert kullanilan <= tanimli, (ad, kullanilan - tanimli)


def test_bat_dosyalari_sadece_yerel_adres_kullanir():
    for ad in BAT_DOSYALARI + PS_DOSYALARI:
        metin = (KOK / ad).read_text(encoding="ascii")
        assert "0.0.0.0" not in metin
        assert "--host" not in metin


def test_kur_bat_atiflari_mevcut():
    metin = (KOK / "kur.bat").read_text(encoding="ascii")
    for yol in re.findall(r"scripts\\([\w.]+)", metin):
        assert (KOK / "scripts" / yol).is_file(), yol
    assert "kurulum_yardimci.py\" kur --kaynak" in metin
    assert "requirements.txt" in metin and "baslat.bat" in metin
    assert "ollama_bul" in metin


def test_gitattributes_crlf():
    if not (KOK / ".gitattributes").exists():
        pytest.skip("kurulu kopyada .gitattributes yok (sadece repoda)")
    metin = (KOK / ".gitattributes").read_text(encoding="utf-8")
    assert "*.bat -text" in metin and "*.ps1 -text" in metin


# ------------------------------------------------------------------ KURULUM.md "İlk 10 dakika"
def _ilk10() -> str:
    metin = (KOK / "docs" / "KURULUM.md").read_text(encoding="utf-8")
    bas = metin.index("## İlk 10 dakika")
    return metin[bas:metin.index("\n## ", bas + 5)]


def test_ilk10_dakika_kurulumun_basinda_ve_dosyalar_var():
    metin = (KOK / "docs" / "KURULUM.md").read_text(encoding="utf-8")
    assert metin.index("## İlk 10 dakika") < metin.index("## Gerekenler")
    bolum = _ilk10()
    for yol in re.findall(r"scripts\\(\w+\.py)", bolum):
        assert (KOK / "scripts" / yol).is_file(), yol
    for bat in re.findall(r"(\w+\.bat)", bolum):
        assert (KOK / bat).is_file(), bat
    # kurulum_yardimci.py'de belgelenen "kontrol" alt komutu gerçekten var.
    assert 'add_parser("kontrol")' in (KOK / "scripts" / "kurulum_yardimci.py").read_text(encoding="utf-8")


def test_ilk10_dakika_beklenen_cevaplar_gercek_araclarla_ayni():
    from types import SimpleNamespace

    from asistan.araclar.hesap import hesapla, tarih_hesapla

    bolum = _ilk10()
    assert "15.03.2027 Pazartesi" in bolum and "107.401,5" in bolum
    r = tarih_hesapla(SimpleNamespace(ek_tatiller=()), "is_gunu_ekle", "05.03.2027", gun=3)
    assert (r["sonuc_tr"], r["gun_adi"]) == ("15.03.2027", "Pazartesi")
    assert float(hesapla(None, "1234,5*87")["sayi"]) == 107401.5


def test_ilk10_dakika_ayar_adlari_config_ornekte_var():
    ornek = yaml.safe_load((KOK / "config.ornek.yaml").read_text(encoding="utf-8"))
    bolum = _ilk10()
    for anahtar in ("akis_yanit", "baglam_token", "izinli_klasorler"):
        assert anahtar in bolum and anahtar in ornek, anahtar
    assert ornek["baglam_token"] == 8192 and ornek["model"] in bolum


# ------------------------------------------------------------------ Windows sağlamlaştırma (2026-12-27)
@pytest.mark.parametrize("ham, beklenen", [
    ('D:"', "D:"),                      # cmd: "D:\" -> Python'a D:" gelir
    ('D:\\Asistan"', "D:\\Asistan"),
    (" D:\\Asistan ", "D:\\Asistan"),
    ("C:\\Users\\Doğukan\\Asistan", "C:\\Users\\Doğukan\\Asistan"),
])
def test_arguman_yolu_sondaki_tirnagi_atar(ham, beklenen):
    assert ky.arguman_yolu(ham) == beklenen


@pytest.mark.parametrize("yol, kok", [
    ("D:", True), ("D:\\", True), ("d:/", True), ("/", True),
    ("D:\\Asistan", False), ("D:\\Asistan\\", False), ("E:\\Yapay Zekâ\\Asistan", False),
])
def test_surucu_koku_mu(yol, kok):
    assert ky.surucu_koku_mu(yol) is kok


def test_kur_surucu_kokune_kurmaz(tmp_path, capsys):
    kaynak = _sahte_repo(tmp_path / "repo")
    for hedef in ('D:"', "D:\\", "/"):
        assert ky.main(["kur", "--kaynak", str(kaynak), "--hedef", hedef]) == 2
        assert "köküne" in capsys.readouterr().out


def test_kur_sondaki_tirnakli_hedefle_calisir(tmp_path, capsys):
    kaynak = _sahte_repo(tmp_path / "repo")
    hedef = tmp_path / "Asistan"
    assert ky.main(["kur", "--kaynak", str(kaynak) + '"', "--hedef", str(hedef) + '"']) == 0
    assert (hedef / "config.yaml").is_file()


def test_yardimci_komutlari_turkce_bosluklu_parantezli_yolda_uctan_uca(tmp_path):
    """kur.bat'in sirayla cagirdigi alt komutlar, ayri surecte, zor bir yol ile."""
    zor = tmp_path / "Doğukan Turan" / "İndirilenler (1)" / "realckck-main"
    kaynak = _sahte_repo(zor)
    hedef = tmp_path / "Yapay Zekâ & Araçlar" / "Asistan"
    betik = str(KOK / "scripts" / "kurulum_yardimci.py")

    def calis(*arg, ortam=None):
        import os
        env = dict(os.environ, PYTHONUTF8="1", **(ortam or {}))
        return subprocess.run([sys.executable, betik, *arg], capture_output=True, text=True,
                              encoding="utf-8", timeout=60, env=env)

    r = calis("kur", "--kaynak", str(kaynak) + "/.", "--hedef", str(hedef))  # kur.bat: KAYNAK=%~dp0.
    assert r.returncode == 0, r.stdout + r.stderr
    r = calis("model", str(hedef / "config.yaml"))
    assert r.returncode == 0 and r.stdout.strip() == "qwen2.5:7b-instruct", r.stdout + r.stderr
    modeller = tmp_path / "boş modeller"
    r = calis("ollama_klasor", "durum", "--hedef", str(hedef), ortam={"OLLAMA_MODELS": str(modeller)})
    assert r.returncode in (0, 1, 10), r.stdout + r.stderr
    assert "Traceback" not in r.stdout + r.stderr
    r = calis("ollama_klasor", "hazirla", "--hedef", str(hedef))
    assert r.returncode == 0, r.stdout + r.stderr
    assert (hedef / "ollama_modeller").is_dir()
    r = calis("ollama_klasor", "deger", "--hedef", str(hedef), ortam={"OLLAMA_MODELS": str(modeller)})
    assert r.returncode == 0 and r.stdout.strip() == str(modeller), r.stdout + r.stderr
    # kontrol: Ollama yok -> anlasilir HATA satiri ve 1, cokme (3) degil
    r = calis("kontrol", str(hedef / "config.yaml"))
    assert r.returncode in (0, 1), r.stdout + r.stderr
    assert "Beklenmeyen hata" not in r.stdout and "Traceback" not in r.stderr
    # ikinci kur: hicbir sey silinmez, config korunur
    (hedef / "config.yaml").write_text((hedef / "config.yaml").read_text(encoding="utf-8") + "\n# elle\n",
                                       encoding="utf-8")
    r = calis("kur", "--kaynak", str(kaynak), "--hedef", str(hedef))
    assert r.returncode == 0 and "korundu" in r.stdout
    assert (hedef / "config.yaml").read_text(encoding="utf-8").endswith("# elle\n")


def _kur_satirlari() -> list[str]:
    return (KOK / "kur.bat").read_text(encoding="ascii").splitlines()


def test_kur_bat_zip_icinden_calistirma_korumasi_ilk_islemden_once():
    satirlar = _kur_satirlari()
    koruma = next(i for i, s in enumerate(satirlar) if "goto kaynak_eksik" in s)
    ilk_is = next(i for i, s in enumerate(satirlar) if "kurulum_yardimci.py" in s and not s.startswith(("rem", "if not exist")))
    assert koruma < ilk_is
    for gerekli in ("scripts\\kurulum_yardimci.py", "requirements.txt", "asistan\\__init__.py"):
        assert any(gerekli in s and "goto kaynak_eksik" in s for s in satirlar), gerekli
    metin = "\n".join(satirlar)
    bolum = metin[metin.index(":kaynak_eksik"):metin.index(":hata")]
    assert "Tumunu ayikla" in bolum and "exit /b 1" in bolum


def test_kur_bat_hedef_normallestirme():
    metin = "\n".join(_kur_satirlari())
    assert 'for %%I in ("%HEDEF%\\.") do set "HEDEF=%%~fI"' in metin
    assert 'if "%HEDEF:~-1%"=="\\" set "HEDEF=%HEDEF%Asistan"' in metin


@pytest.mark.parametrize("ad", BAT_DOSYALARI)
def test_bat_cmd_tuzaklari(ad):
    """Yolda bosluk, parantez (Program Files (x86)), & ya da ! olunca bozulan kaliplar olmasin."""
    for satir in (KOK / ad).read_text(encoding="ascii").splitlines():
        kod = satir.strip()
        if kod.lower().startswith("rem"):
            continue
        assert "EnableDelayedExpansion" not in kod, "yolda ! olunca bozulur"
        assert not kod.endswith("("), f"cok satirli ( ) blogu: icindeki %YOL% parantezle bozulur: {satir}"
        # yol degiskenleri her zaman tirnak icinde
        temiz = re.sub(r'"[^"]*"', '""', kod)
        assert not re.search(r"%(HEDEF|KAYNAK|OLLAMA|MKLASOR|OLLAMA_MODELS|LOCALAPPDATA)%", temiz), satir
