"""kur.bat'in Python tarafi: dosya kopyalama, config.yaml olusturma, model adi, kurulum kontrolu.

Kullanim (kur.bat bunlari kendisi cagirir):
  py scripts\\kurulum_yardimci.py kur --kaynak <repo klasoru> --hedef D:\\Asistan
  <hedef>\\.venv\\Scripts\\python.exe scripts\\kurulum_yardimci.py model config.yaml
  <hedef>\\.venv\\Scripts\\python.exe scripts\\kurulum_yardimci.py kontrol config.yaml
  <hedef>\\.venv\\Scripts\\python.exe scripts\\kurulum_yardimci.py ollama_klasor durum|deger|hazirla|eski|kopyala --hedef D:\\Asistan

`kur` komutu SADECE standart kutuphaneyi kullanir (venv ve PyYAML henuz yokken calisir).
Kurallar: hicbir sey silinmez; var olan kod uzerine yazilmadan once yedeklenir;
config.yaml, veri\\, logs\\, yedekler\\, .venv\\ asla degistirilmez.

Linux'ta pytest ile test edildi; Windows PC'de TEST EDILMEDI.
"""

from __future__ import annotations

import argparse
import filecmp
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path, PureWindowsPath

MIN_PYTHON = (3, 11)

# Kaynaktan hedefe kopyalanan ogeler (repo kokune gore).
KOPYALANACAKLAR = (
    "asistan",
    "scripts",
    "tests",
    "docs",
    "README.md",
    "requirements.txt",
    "requirements-dogrulanmis.txt",
    "pyproject.toml",
    "config.ornek.yaml",
    "kur.bat",
    "baslat.bat",
    "model_sec.bat",
)
# Hedefte kullaniciya ait olan, kurulumun asla dokunmadigi ogeler.
KORUNANLAR = ("config.yaml", "veri", "logs", "yedekler", ".venv", "ollama_modeller")
ATLANAN_ADLAR = {"__pycache__", ".pytest_cache", ".git"}
ATLANAN_UZANTILAR = {".pyc", ".pyo"}


class KurulumHatasi(Exception):
    """Kullaniciya Turkce gosterilecek kurulum hatasi."""


# ---------------------------------------------------------------- yardimcilar
def _yaz(metin: str = "") -> None:
    print(metin, flush=True)


def python_uygun(surum: tuple[int, ...] | None = None) -> bool:
    surum = tuple(surum or sys.version_info[:2])
    return surum[:2] >= MIN_PYTHON


def _atla(yol: Path) -> bool:
    return yol.name in ATLANAN_ADLAR or yol.suffix in ATLANAN_UZANTILAR


def _dosyalari_gez(kok: Path):
    """kok altindaki kopyalanacak dosyalari (goreli yol, mutlak yol) olarak verir."""
    for ad in KOPYALANACAKLAR:
        oge = kok / ad
        if not oge.exists():
            continue
        if oge.is_file():
            yield Path(ad), oge
            continue
        for dizin, alt_dizinler, dosyalar in os.walk(oge):
            # Kisayol/junction izlenmez; onbellek klasorleri atlanir.
            alt_dizinler[:] = sorted(
                d for d in alt_dizinler if d not in ATLANAN_ADLAR and not (Path(dizin) / d).is_symlink()
            )
            for dosya in sorted(dosyalar):
                tam = Path(dizin) / dosya
                if _atla(tam) or tam.is_symlink():
                    continue
                yield tam.relative_to(kok), tam


def _ayni_klasor(a: Path, b: Path) -> bool:
    try:
        return os.path.normcase(str(a.resolve())) == os.path.normcase(str(b.resolve()))
    except OSError:
        return False


def kopyalama_plani(kaynak: Path, hedef: Path) -> dict[str, list[Path]]:
    """Hangi dosyalar yeni, hangileri degisecek, hangileri ayni: hicbir sey yazmaz."""
    plan: dict[str, list[Path]] = {"yeni": [], "degisen": [], "ayni": []}
    for goreli, tam in _dosyalari_gez(kaynak):
        if goreli.parts[0] in KORUNANLAR:  # emniyet: kaynakta olsa bile
            continue
        hedef_dosya = hedef / goreli
        if not hedef_dosya.exists():
            plan["yeni"].append(goreli)
        elif hedef_dosya.is_file() and filecmp.cmp(tam, hedef_dosya, shallow=False):
            plan["ayni"].append(goreli)
        else:
            plan["degisen"].append(goreli)
    return plan


def _yedek_klasoru(hedef: Path, simdi: datetime) -> Path:
    temel = hedef / "yedekler" / f"kurulum_{simdi:%Y%m%d_%H%M%S}"
    aday, i = temel, 1
    while aday.exists():  # yedek asla ezilmez
        aday = temel.with_name(f"{temel.name}_{i}")
        i += 1
    return aday


def kodu_kopyala(kaynak: Path, hedef: Path, simdi: datetime | None = None) -> dict:
    """Kodu hedefe kopyalar. Degisecek dosyalar once yedeklenir. Silme yok."""
    simdi = simdi or datetime.now()
    kaynak, hedef = Path(kaynak), Path(hedef)
    if not (kaynak / "asistan" / "__init__.py").is_file():
        raise KurulumHatasi(f"Kaynak klasörde asistan kodu yok: {kaynak}")
    if _ayni_klasor(kaynak, hedef):
        return {"kopyalandi": 0, "yedeklendi": 0, "yedek_klasoru": None, "not": "Kaynak ve hedef aynı klasör, kopyalama atlandı."}
    try:
        hedef.relative_to(kaynak)
        raise KurulumHatasi("Hedef klasör, kaynak klasörün içinde olamaz.")
    except ValueError:
        pass

    hedef.mkdir(parents=True, exist_ok=True)
    plan = kopyalama_plani(kaynak, hedef)
    yedek = None
    for goreli in plan["degisen"]:
        eski = hedef / goreli
        if yedek is None:
            yedek = _yedek_klasoru(hedef, simdi)
        hedefteki_yedek = yedek / goreli
        hedefteki_yedek.parent.mkdir(parents=True, exist_ok=True)
        if eski.is_dir():
            raise KurulumHatasi(f"Hedefte dosya yerine klasör var, elle bakın: {eski}")
        shutil.copy2(eski, hedefteki_yedek)
    for goreli in plan["yeni"] + plan["degisen"]:
        hedef_dosya = hedef / goreli
        hedef_dosya.parent.mkdir(parents=True, exist_ok=True)
        gecici = hedef_dosya.with_name(hedef_dosya.name + ".kurulum_gecici")
        shutil.copy2(kaynak / goreli, gecici)
        os.replace(gecici, hedef_dosya)
    for klasor in ("veri", "logs", "yedekler"):
        (hedef / klasor).mkdir(exist_ok=True)
    sonuc = {
        "kopyalandi": len(plan["yeni"]) + len(plan["degisen"]),
        "yeni": len(plan["yeni"]),
        "guncellendi": len(plan["degisen"]),
        "yedeklendi": len(plan["degisen"]),
        "yedek_klasoru": str(yedek) if yedek else None,
    }
    _kurulum_logu(hedef, {"islem": "kurulum:kopyala", "kaynak": str(kaynak), **sonuc}, simdi)
    return sonuc


def _kurulum_logu(hedef: Path, kayit: dict, simdi: datetime) -> None:
    """Asistanin islem loguyla ayni dosya ve bicim (JSONL)."""
    log = hedef / "logs" / "islem_gecmisi.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    satir = {"zaman": simdi.isoformat(timespec="seconds"), "islem": kayit.pop("islem"), "basarili": True, **kayit}
    with open(log, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(satir, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- config.yaml
def _yaml_tirnak(yol: str) -> str:
    return "'" + yol.replace("'", "''") + "'"


def varsayilan_izinli_klasorler(hedef: str, kullanici_profili: str | None = None) -> list[str]:
    """D:\\Asistan gibi ayri bir veri surucusunde: o surucunun koku (D:\\).
    C: (sistem surucusu) uzerinde: tum C:\\ yerine kullanicinin Belgeler/Masaustu/Indirilenler klasorleri."""
    surucu = PureWindowsPath(hedef).drive.upper()
    if surucu and surucu != "C:":
        return [surucu + "\\"]
    profil = kullanici_profili or os.environ.get("USERPROFILE") or str(Path.home())
    p = PureWindowsPath(profil)
    return [str(p / "Documents"), str(p / "Desktop"), str(p / "Downloads")]


def config_metni(ornek_metin: str, hedef: str, izinli: list[str]) -> str:
    """config.ornek.yaml'daki kok_dizin ve izinli_klasorler satirlarini degistirir, yorumlari korur."""
    metin, n = re.subn(r"(?m)^kok_dizin:.*$", lambda _: "kok_dizin: " + _yaml_tirnak(hedef), ornek_metin)
    if n != 1:
        raise KurulumHatasi("config.ornek.yaml içinde 'kok_dizin' satırı bulunamadı.")
    liste = "".join(f"\n  - {_yaml_tirnak(k)}" for k in izinli)
    metin, n = re.subn(
        r"(?m)^izinli_klasorler:[ \t]*(?:\n[ \t]+-[^\n]*)*", lambda _: "izinli_klasorler:" + liste, metin
    )
    if n != 1:
        raise KurulumHatasi("config.ornek.yaml içinde 'izinli_klasorler' bulunamadı.")
    return metin


def config_olustur(hedef: Path, izinli: list[str] | None = None) -> tuple[bool, Path]:
    """config.yaml yoksa olusturur. Varsa ASLA degistirmez. (olusturuldu_mu, yol) dondurur."""
    hedef = Path(hedef)
    config = hedef / "config.yaml"
    if config.exists():
        return False, config
    ornek = hedef / "config.ornek.yaml"
    if not ornek.is_file():
        raise KurulumHatasi(f"config.ornek.yaml bulunamadı: {ornek}")
    hedef_metni = str(PureWindowsPath(str(hedef))) if os.name == "nt" else str(hedef)
    izinli = izinli or varsayilan_izinli_klasorler(hedef_metni)
    metin = config_metni(ornek.read_text(encoding="utf-8-sig"), hedef_metni, izinli)
    # "x" kipi: arada biri olusturduysa ezmez (FileExistsError).
    try:
        with open(config, "x", encoding="utf-8") as f:
            f.write(metin)
    except FileExistsError:
        return False, config
    return True, config


# ---------------------------------------------------------------- Ollama model klasoru
# Ollama modelleri varsayilan olarak %USERPROFILE%\\.ollama\\models (C:) altina indirir.
# OLLAMA_MODELS kullanici ortam degiskeni ayarlanirsa Ollama sunucusu modelleri oraya yazar/okur.
# Ortam degiskenini kur.bat `setx` ile ayarlar; bu bolum sadece karar, klasor ve kopyalama isini yapar.
# Eski modeller ASLA silinmez/tasinmaz: istenirse sadece KOPYALANIR.
MODEL_KLASOR_ADI = "ollama_modeller"
ATLA_KODU = 10  # kur.bat icin: "soru sormaya gerek yok"
GB = 1024 ** 3
C_AZ_BOS_GB = 15  # bunun altindaysa C: "dolu" sayilir (model ~5 GB + Windows guncellemeleri; TAHMIN)
EK_PAY_BAYT = 1 * GB  # kopyalamada hedefte birakilacak bos alan


def _kullanici_ortam_degeri(ad: str) -> str | None:
    """Windows'ta HKCU\\Environment'tan okur (setx'in yazdigi yer). Baska sistemde None."""
    if os.name != "nt":
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as anahtar:
            deger, _ = winreg.QueryValueEx(anahtar, ad)
            return str(deger) or None
    except OSError:
        return None


def varsayilan_model_klasoru(ortam: dict | None = None) -> Path:
    ortam = os.environ if ortam is None else ortam
    profil = ortam.get("USERPROFILE") or ortam.get("HOME") or str(Path.home())
    return Path(profil) / ".ollama" / "models"


def _bos_alan(yol: Path) -> int | None:
    """yol'un (ya da var olan ilk ust klasorunun) bulundugu surucudeki bos alan (bayt)."""
    for aday in (yol, *yol.parents):
        try:
            if aday.exists():
                return shutil.disk_usage(aday).free
        except OSError:
            return None
    return None


def _klasor_boyutu(kok: Path) -> tuple[int, int]:
    """(dosya sayisi, toplam bayt). Kisayollar (symlink) izlenmez."""
    sayi = boyut = 0
    if not kok.is_dir():
        return 0, 0
    for klasor, alt, dosyalar in os.walk(kok, followlinks=False):
        for ad in dosyalar:
            yol = Path(klasor) / ad
            try:
                if yol.is_symlink() or not yol.is_file():
                    continue
                boyut += yol.stat().st_size
                sayi += 1
            except OSError:
                continue
    return sayi, boyut


def _model_var_mi(kok: Path) -> bool:
    manifest = kok / "manifests"
    if not manifest.is_dir():
        return False
    return any(p.is_file() for p in manifest.rglob("*"))


def _gb(bayt: int | None) -> str:
    return "?" if bayt is None else f"{bayt / GB:.1f} GB".replace(".", ",")


def model_klasoru_durumu(hedef: Path, ortam: dict | None = None, kullanici_degeri=_kullanici_ortam_degeri,
                         bos_alan=_bos_alan) -> dict:
    """kur.bat'in soracagi soruya karar verir.

    karar: "sor" (OLLAMA_MODELS yok, hedef C: disinda) / "ayarli" (zaten ayarli) / "gerek_yok" (hedef C:'de).
    """
    ortam = os.environ if ortam is None else ortam
    onerilen = Path(hedef) / MODEL_KLASOR_ADI
    mevcut = (ortam.get("OLLAMA_MODELS") or "").strip() or (kullanici_degeri("OLLAMA_MODELS") or "").strip() or None
    varsayilan = varsayilan_model_klasoru(ortam)
    hedef_surucu = PureWindowsPath(str(hedef)).drive.upper()
    varsayilan_surucu = PureWindowsPath(str(varsayilan)).drive.upper()
    d = {
        "onerilen": onerilen,
        "mevcut": Path(mevcut) if mevcut else None,
        "varsayilan": varsayilan,
        "varsayilan_bos": bos_alan(varsayilan),
        "hedef_bos": bos_alan(Path(hedef)),
        "eski_model_var": _model_var_mi(varsayilan),
    }
    d["c_dolu"] = d["varsayilan_bos"] is not None and d["varsayilan_bos"] < C_AZ_BOS_GB * GB
    if mevcut:
        d["karar"] = "ayarli"
    elif hedef_surucu and hedef_surucu == varsayilan_surucu:
        d["karar"] = "gerek_yok"
    else:
        d["karar"] = "sor"
    return d


def model_klasoru_degeri(ortam: dict | None = None, kullanici_degeri=_kullanici_ortam_degeri) -> str | None:
    """OLLAMA_MODELS degeri: once bu surecin ortami, yoksa kullanici ortami (HKCU\\Environment, setx'in
    yazdigi yer). kur.bat eski ortamli bir pencereden acildiysa setx'li deger sadece kayit defterindedir;
    bu durumda kur.bat degeri bu pencereye de `set` eder ki burada baslatilan `ollama serve` gorsun.
    cmd'de `set "X=..."` ile guvenle okunamayacak degerler (satir sonu, cift tirnak) None doner."""
    ortam = os.environ if ortam is None else ortam
    deger = (ortam.get("OLLAMA_MODELS") or "").strip() or (kullanici_degeri("OLLAMA_MODELS") or "").strip()
    if not deger or any(k in deger for k in ('"', "\n", "\r")):
        return None
    return deger


def model_klasoru_hazirla(hedef: Path, simdi: datetime | None = None) -> Path:
    """<hedef>\\ollama_modeller klasorunu olusturur (varsa dokunmaz) ve kurulum loguna yazar."""
    simdi = simdi or datetime.now()
    klasor = Path(hedef) / MODEL_KLASOR_ADI
    if klasor.exists() and not klasor.is_dir():
        raise KurulumHatasi(f"{klasor} bir dosya, klasör değil. Adını değiştirip tekrar deneyin.")
    if klasor.is_symlink():
        raise KurulumHatasi(f"{klasor} bir kısayol (symlink); güvenlik için kullanılmadı.")
    klasor.mkdir(parents=True, exist_ok=True)
    deneme = klasor / ".yazma_denemesi"
    try:
        deneme.write_text("ok", encoding="utf-8")
    except OSError as e:
        raise KurulumHatasi(f"{klasor} klasörüne yazılamıyor: {e}") from e
    _kurulum_logu(Path(hedef), {"islem": "ollama_model_klasoru", "klasor": str(klasor)}, simdi)
    return klasor


def modelleri_kopyala(kaynak: Path, hedef_klasor: Path, yaz=_yaz, bos_alan=_bos_alan) -> dict:
    """Eski Ollama modellerini yeni klasore KOPYALAR (kaynak hic degismez).

    Hedefte ayni adli ve ayni boyutlu dosya varsa atlanir (yarida kalan kopya tekrar calistirilinca
    kaldigi yerden devam eder). Her dosya once gecici ada yazilir, bitince yerine konur.
    """
    kaynak, hedef_klasor = Path(kaynak), Path(hedef_klasor)
    if not _model_var_mi(kaynak):
        raise KurulumHatasi(f"{kaynak} içinde kopyalanacak model yok.")
    try:
        if _ayni_klasor(kaynak, hedef_klasor) or hedef_klasor.resolve().is_relative_to(kaynak.resolve()) \
                or kaynak.resolve().is_relative_to(hedef_klasor.resolve()):
            raise KurulumHatasi("Eski ve yeni model klasörü aynı ya da iç içe; kopyalanmadı.")
    except OSError as e:
        raise KurulumHatasi(f"Klasörler okunamadı: {e}") from e

    plan: list[tuple[Path, Path, int]] = []
    for alt in ("manifests", "blobs"):
        kok = kaynak / alt
        if not kok.is_dir():
            continue
        for klasor, _, dosyalar in os.walk(kok, followlinks=False):
            for ad in sorted(dosyalar):
                k = Path(klasor) / ad
                if k.is_symlink() or not k.is_file() or ad.endswith(".kopyalaniyor") or ad.endswith("-partial"):
                    continue  # -partial: Ollama'nin yarim indirmesi
                h = hedef_klasor / k.relative_to(kaynak)
                boyut = k.stat().st_size
                if h.is_file() and h.stat().st_size == boyut:
                    continue
                if h.exists() and not h.is_file():
                    raise KurulumHatasi(f"{h} bir klasör; kopyalanmadı.")
                plan.append((k, h, boyut))
    # Bloblar once, manifestler en son: yarida kalirsa Ollama eksik modeli "var" sanmasin.
    plan.sort(key=lambda x: 0 if x[0].relative_to(kaynak).parts[0] == "blobs" else 1)
    gereken = sum(b for _, _, b in plan)
    bos = bos_alan(hedef_klasor)
    if bos is not None and gereken + EK_PAY_BAYT > bos:
        raise KurulumHatasi(f"Yeni klasörde yer yok: {_gb(gereken)} gerekli, {_gb(bos)} boş.")
    yaz(f"        Kopyalanacak: {len(plan)} dosya, {_gb(gereken)}")
    kopyalanan = 0
    for i, (k, h, boyut) in enumerate(plan, 1):
        h.parent.mkdir(parents=True, exist_ok=True)
        gecici = h.with_name(h.name + ".kopyalaniyor")
        if boyut >= 100 * 1024 ** 2:
            yaz(f"        [{i}/{len(plan)}] {k.name[:24]} ({_gb(boyut)})...")
        shutil.copyfile(k, gecici)
        if gecici.stat().st_size != boyut:
            raise KurulumHatasi(f"{k.name} eksik kopyalandı; kur.bat'i tekrar çalıştırın.")
        os.replace(gecici, h)
        kopyalanan += 1
    return {"kopyalanan": kopyalanan, "bayt": gereken}


def model_klasoru_kontrol(ortam: dict | None = None, kullanici_degeri=_kullanici_ortam_degeri,
                          bos_alan=_bos_alan) -> tuple[str, str, str]:
    """Kontrol listesi satiri: modeller nerede, o surucude ne kadar yer var."""
    ortam = os.environ if ortam is None else ortam
    deger = (ortam.get("OLLAMA_MODELS") or "").strip() or (kullanici_degeri("OLLAMA_MODELS") or "").strip()
    klasor = Path(deger) if deger else varsayilan_model_klasoru(ortam)
    bos = bos_alan(klasor)
    ayrinti = f"{klasor} ({'OLLAMA_MODELS' if deger else 'Ollama varsayılanı'}), boş alan {_gb(bos)}"
    if bos is not None and bos < 6 * GB:
        return "UYARI", "Model klasörü", ayrinti + " — yeni model için yer az"
    return "TAMAM", "Model klasörü", ayrinti


# ---------------------------------------------------------------- kontrol
def kontrol_et(config_yolu: Path, llm=None) -> list[tuple[str, str, str]]:
    """Kurulum sonrasi kontroller: (durum, baslik, ayrinti). durum: TAMAM / UYARI / HATA."""
    sonuc: list[tuple[str, str, str]] = []

    def ekle(durum, baslik, ayrinti=""):
        sonuc.append((durum, baslik, ayrinti))

    surum = ".".join(map(str, sys.version_info[:3]))
    ekle("TAMAM" if python_uygun() else "HATA", "Python sürümü", surum)

    eksik = []
    # (gorunen ad, denenecek modul adlari)
    for ad, moduller in (("PyYAML", ("yaml",)), ("httpx", ("httpx",)), ("pypdf", ("pypdf",)),
                         ("python-docx", ("docx",)), ("openpyxl", ("openpyxl",)), ("fastapi", ("fastapi",)),
                         ("uvicorn", ("uvicorn",)), ("python-multipart", ("python_multipart", "multipart"))):
        for modul in moduller:
            try:
                __import__(modul)
                break
            except Exception:  # noqa: BLE001 - kurulum raporu, her hatayi say
                continue
        else:
            eksik.append(ad)
    ekle("HATA" if eksik else "TAMAM", "Python paketleri", ("eksik: " + ", ".join(eksik)) if eksik else "hepsi yüklü")
    if eksik:
        return sonuc

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from asistan.config import AyarHatasi, ayarlari_yukle

    try:
        ayarlar = ayarlari_yukle(config_yolu)
    except AyarHatasi as e:
        ekle("HATA", "config.yaml", str(e))
        return sonuc
    ekle("TAMAM", "config.yaml", f"model: {ayarlar.model}")

    try:
        ayarlar.kok_dizin.mkdir(parents=True, exist_ok=True)
        deneme = ayarlar.kok_dizin / "veri" / ".yazma_denemesi"
        deneme.parent.mkdir(parents=True, exist_ok=True)
        deneme.write_text("ok", encoding="utf-8")
        ekle("TAMAM", "Kurulum klasörüne yazma", str(ayarlar.kok_dizin))
    except OSError as e:
        ekle("HATA", "Kurulum klasörüne yazma", f"{ayarlar.kok_dizin}: {e}")

    for klasor in ayarlar.izinli_klasorler:
        ekle("TAMAM" if klasor.is_dir() else "UYARI", "İzinli klasör", f"{klasor}" + ("" if klasor.is_dir() else " (bulunamadı)"))

    ekle(*model_klasoru_kontrol())

    if llm is None:
        from asistan.llm import OllamaLLM

        llm = OllamaLLM(ayarlar.model, ayarlar.ollama_url, secenekler={"num_ctx": ayarlar.baglam_token})
    try:
        yuklu = llm.modeller()
    except Exception as e:  # noqa: BLE001
        ekle("HATA", "Ollama", f"bağlanılamadı ({ayarlar.ollama_url}). Ollama açık mı? ({e})")
        return sonuc
    ekle("TAMAM", "Ollama", "çalışıyor")
    if ayarlar.model in yuklu or f"{ayarlar.model}:latest" in yuklu:
        ekle("TAMAM", "Model", ayarlar.model)
    else:
        ekle("HATA", "Model", f"{ayarlar.model} yüklü değil. Çalıştırın: ollama pull {ayarlar.model}")
    return sonuc


def model_adi(config_yolu: Path) -> str:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from asistan.config import ayarlari_yukle

    return ayarlari_yukle(config_yolu).model


def ollama_klasor_komutu(islem: str, hedef: Path) -> int:
    """kur.bat icin. Donus: 0 = devam/soru sor, ATLA_KODU = gerek yok, 2 = hata."""
    if islem == "durum":
        d = model_klasoru_durumu(hedef)
        _yaz(f"        C: (varsayılan model klasörü {d['varsayilan']}) boş alan: {_gb(d['varsayilan_bos'])}")
        if d["karar"] == "ayarli":
            _yaz(f"[TAMAM] Modeller zaten ayarlı klasörde: OLLAMA_MODELS = {d['mevcut']}")
            return ATLA_KODU
        if d["karar"] == "gerek_yok":
            _yaz("[TAMAM] Asistan zaten C: sürücüsüne kuruluyor; modeller Ollama'nın kendi klasöründe kalacak.")
            return ATLA_KODU
        _yaz(f"        {hedef} sürücüsünde boş alan: {_gb(d['hedef_bos'])}")
        if d["c_dolu"]:
            _yaz(f"[UYARI] C: sürücüsünde {C_AZ_BOS_GB} GB'tan az yer var. Modelleri {d['onerilen']} altına almanız önerilir.")
        else:
            _yaz(f"        İsterseniz modeller (~5 GB her biri) C: yerine {d['onerilen']} altına indirilebilir.")
        if d["hedef_bos"] is not None and d["hedef_bos"] < 6 * GB:
            _yaz(f"[UYARI] {hedef} sürücüsünde de 6 GB'tan az yer var.")
        return 0
    if islem == "deger":
        # kur.bat bunu `for /f` ile okur: sadece deger, tek satir; yoksa hicbir sey yazmaz.
        deger = model_klasoru_degeri()
        if deger:
            print(deger)
        return 0
    if islem == "hazirla":
        klasor = model_klasoru_hazirla(hedef)
        _yaz(f"[TAMAM] Model klasörü hazır: {klasor}")
        return 0
    if islem == "eski":
        eski = varsayilan_model_klasoru()
        yeni = Path(hedef) / MODEL_KLASOR_ADI
        if not _model_var_mi(eski) or _ayni_klasor(eski, yeni):
            return ATLA_KODU
        sayi, boyut = _klasor_boyutu(eski)
        _yaz(f"        Bilgisayarda daha önce indirilmiş modeller var: {eski} ({_gb(boyut)}).")
        _yaz("        Kopyalanırsa tekrar indirmek gerekmez. Eskiler SİLİNMEZ; yer açmak isterseniz sonra kendiniz silebilirsiniz.")
        return 0
    if islem == "kopyala":
        eski = varsayilan_model_klasoru()
        yeni = Path(hedef) / MODEL_KLASOR_ADI
        s = modelleri_kopyala(eski, yeni)
        _kurulum_logu(Path(hedef), {"islem": "ollama_model_kopyala", "kaynak": str(eski), "hedef": str(yeni),
                                    "dosya": s["kopyalanan"], "bayt": s["bayt"]}, datetime.now())
        _yaz(f"[TAMAM] {s['kopyalanan']} dosya kopyalandı ({_gb(s['bayt'])}). Eski klasöre dokunulmadı: {eski}")
        return 0
    raise KurulumHatasi(f"Bilinmeyen işlem: {islem}")


# ---------------------------------------------------------------- komut satiri
def arguman_yolu(ham: str) -> str:
    """cmd'den gelen yol argümanını temizler.

    Windows'ta `"D:\\"` gibi ters bölüyle biten tırnaklı argüman Python'a `D:"` olarak
    gelir (ters bölü tırnağı kaçırır). Sondaki tırnak ve boşluklar atılır.
    """
    return ham.strip().rstrip('"').strip()


def surucu_koku_mu(yol: str) -> bool:
    """`D:`, `D:\\`, `D:/` gibi bir sürücü kökü mü? (Linux'ta '/' de kök sayılır.)"""
    p = PureWindowsPath(yol)
    if p.drive and str(p).rstrip("\\/") == p.drive.rstrip("\\/"):
        return True
    return yol.strip() in ("/", "\\")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Asistan kurulum yardimcisi")
    alt = ap.add_subparsers(dest="komut", required=True)
    k = alt.add_parser("kur")
    k.add_argument("--kaynak", required=True)
    k.add_argument("--hedef", required=True)
    m = alt.add_parser("model")
    m.add_argument("config")
    c = alt.add_parser("kontrol")
    c.add_argument("config")
    o = alt.add_parser("ollama_klasor")
    o.add_argument("islem", choices=("durum", "deger", "hazirla", "eski", "kopyala"))
    o.add_argument("--hedef", required=True)
    a = ap.parse_args(argv)

    try:
        if a.komut == "kur":
            if not python_uygun():
                raise KurulumHatasi(f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} veya üstü gerekli.")
            a.hedef = arguman_yolu(a.hedef)
            a.kaynak = arguman_yolu(a.kaynak)
            if surucu_koku_mu(a.hedef):
                raise KurulumHatasi(
                    f"Sürücünün köküne ({a.hedef}) kurulmaz; bir klasör verin, örnek: kur.bat D:\\Asistan"
                )
            hedef = Path(a.hedef)
            surucu = PureWindowsPath(a.hedef).drive
            if os.name == "nt" and surucu and not Path(surucu + "\\").exists():
                raise KurulumHatasi(
                    f"{surucu} sürücüsü bu bilgisayarda yok. Başka bir yere kurmak için örnek: kur.bat C:\\Asistan"
                )
            s = kodu_kopyala(Path(a.kaynak), hedef)
            if s.get("not"):
                _yaz(f"[TAMAM] {s['not']}")
            else:
                _yaz(f"[TAMAM] Kod kopyalandı: {s['yeni']} yeni, {s['guncellendi']} güncellendi.")
                if s["yedek_klasoru"]:
                    _yaz(f"        Eski sürüm yedeklendi: {s['yedek_klasoru']}")
            olustu, yol = config_olustur(hedef)
            if olustu:
                _yaz(f"[TAMAM] Ayar dosyası oluşturuldu: {yol}")
            else:
                _yaz(f"[TAMAM] Mevcut ayar dosyası korundu (değiştirilmedi): {yol}")
            return 0
        if a.komut == "model":
            print(model_adi(Path(a.config)))
            return 0
        if a.komut == "ollama_klasor":
            return ollama_klasor_komutu(a.islem, Path(a.hedef))
        if a.komut == "kontrol":
            sonuc = kontrol_et(Path(a.config))
            for durum, baslik, ayrinti in sonuc:
                _yaz(f"[{durum}] {baslik}" + (f": {ayrinti}" if ayrinti else ""))
            return 1 if any(d == "HATA" for d, _, _ in sonuc) else 0
    except KurulumHatasi as e:
        _yaz(f"[HATA] {e}")
        return 2
    except Exception as e:  # noqa: BLE001 - kullaniciya anlasilir mesaj
        _yaz(f"[HATA] Beklenmeyen hata: {type(e).__name__}: {e}")
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
