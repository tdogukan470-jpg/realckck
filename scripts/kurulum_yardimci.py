"""kur.bat'in Python tarafi: dosya kopyalama, config.yaml olusturma, model adi, kurulum kontrolu.

Kullanim (kur.bat bunlari kendisi cagirir):
  py scripts\\kurulum_yardimci.py kur --kaynak <repo klasoru> --hedef D:\\Asistan
  <hedef>\\.venv\\Scripts\\python.exe scripts\\kurulum_yardimci.py model config.yaml
  <hedef>\\.venv\\Scripts\\python.exe scripts\\kurulum_yardimci.py kontrol config.yaml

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
    "pyproject.toml",
    "config.ornek.yaml",
    "kur.bat",
    "baslat.bat",
)
# Hedefte kullaniciya ait olan, kurulumun asla dokunmadigi ogeler.
KORUNANLAR = ("config.yaml", "veri", "logs", "yedekler", ".venv")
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


# ---------------------------------------------------------------- komut satiri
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
    a = ap.parse_args(argv)

    try:
        if a.komut == "kur":
            if not python_uygun():
                raise KurulumHatasi(f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} veya üstü gerekli.")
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
