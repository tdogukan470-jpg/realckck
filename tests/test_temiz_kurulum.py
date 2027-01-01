"""Son kontrol: "ZIP indirmiş gibi" temiz kurulum.

1. Repo kökündeki her dosya/klasör kurulumla D:\\Asistan'a kopyalanıyor mu (model_sec.bat bir kez unutulmuştu).
2. Belgelerin andığı D:\\Asistan\\... yolları, .bat ve scripts\\*.py dosyaları gerçekten var ve kurulumda bulunuyor mu.
3. requirements.txt, asistan/ ve scripts/ altındaki her üçüncü parti içe aktarmayı karşılıyor mu (eksik/fazla).
4. Uçtan uca: kaynak geçici klasöre kopyalanır, `kurulum_yardimci kur` çalışır, kurulan klasörde
   GERÇEK `python -m asistan.web config.yaml` alt süreç olarak açılır (OllamaLLM + uvicorn), sahte bir
   Ollama HTTP sunucusuna bağlanır; sohbet -> onay kutusu -> onay -> dosya taşındı -> işlem logu.

Windows PC'de TEST EDİLMEDİ (Linux'ta alt süreçle; .bat'ler burada çalışmaz).
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

KOK = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("kurulum_yardimci_tk", KOK / "scripts" / "kurulum_yardimci.py")
ky = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ky)

BELGELER = [KOK / "README.md", *sorted((KOK / "docs").glob("*.md"))]
# Kurulumdan sonra çalışırken oluşan ya da kullanıcının oluşturduğu kök ögeler (kopyalanmaz).
CALISMA_ANINDA = set(ky.KORUNANLAR)


def _kok_ogeleri() -> list[str]:
    adlar = []
    for oge in KOK.iterdir():
        ad = oge.name
        if ad.startswith(".") or ad in ky.ATLANAN_ADLAR or ad in CALISMA_ANINDA or ad.endswith(".egg-info"):
            continue
        adlar.append(ad)
    return sorted(adlar)


def test_repo_kokundeki_her_oge_kurulumda_kopyalaniyor():
    eksik = [ad for ad in _kok_ogeleri() if ad not in ky.KOPYALANACAKLAR]
    assert not eksik, f"Kurulum bunları D:\\Asistan'a kopyalamıyor: {eksik}"


def test_kopyalanacaklar_listesindeki_her_oge_repoda_var():
    olmayan = [ad for ad in ky.KOPYALANACAKLAR if not (KOK / ad).exists()]
    assert not olmayan, olmayan


def _belge_metni() -> str:
    return "\n".join(b.read_text(encoding="utf-8") for b in BELGELER)


def test_belgelerdeki_asistan_yollari_kurulumda_var():
    # D:\Asistan\baslat.bat, D:\Asistan\veri\notlar.db ... -> ilk parça kopyalanan ya da çalışırken oluşan bir öge olmalı.
    ilk_parcalar = set(re.findall(r"D:\\Asistan\\([A-Za-z0-9_.\-]+)", _belge_metni()))
    assert "model_sec.bat" in ilk_parcalar and "baslat.bat" in ilk_parcalar  # testin kendisi bir şey yakalıyor mu
    bilinmeyen = sorted(p for p in ilk_parcalar if p not in ky.KOPYALANACAKLAR and p not in CALISMA_ANINDA)
    assert not bilinmeyen, f"Belgelerde anılan ama kurulumda olmayan: {bilinmeyen}"


def test_belgelerde_anilan_bat_ve_betikler_var_ve_kopyalaniyor():
    metin = _belge_metni()
    batlar = set(re.findall(r"\b([a-z_]+\.bat)\b", metin))
    assert {"kur.bat", "baslat.bat", "model_sec.bat"} <= batlar
    for bat in batlar:
        assert (KOK / bat).is_file(), bat
        assert bat in ky.KOPYALANACAKLAR, bat
    for betik in set(re.findall(r"scripts[\\/]([a-z_]+\.(?:py|ps1))", metin)):
        assert (KOK / "scripts" / betik).is_file(), betik


def test_sorun_tablosundaki_ekran_mesajlari_kodda_var():
    """KURULUM.md "Sorun çıkarsa" tablosunda `...` içinde yazılan ekran mesajları gerçekten bir yerde basılıyor mu."""
    kurulum = (KOK / "docs" / "KURULUM.md").read_text(encoding="utf-8")
    tablo = kurulum.split("## Sorun çıkarsa", 1)[1].split("\n## ", 1)[0]
    kaynaklar = "\n".join(
        p.read_text(encoding="utf-8")
        for p in [KOK / "kur.bat", KOK / "baslat.bat", KOK / "model_sec.bat", *KOK.glob("scripts/*.py"),
                  *KOK.glob("asistan/**/*.py"), KOK / "asistan" / "web" / "static" / "index.html"]
    )
    mesajlar = []
    for satir in tablo.splitlines():
        if satir.startswith("| ") and not satir.startswith("| Ekranda") and not satir.startswith("|---"):
            mesajlar += re.findall(r"`([^`]+)`", satir.split("|")[1])
    assert len(mesajlar) >= 8
    # "D: sürücüsü ..." kodda f-string: "{surucu} sürücüsü ...".
    eksik = [m for m in mesajlar if m not in kaynaklar and re.sub(r"^[A-Z]: ", "", m) not in kaynaklar]
    assert not eksik, f"Belgede var, kodda yok: {eksik}"


# --------------------------------------------------------------- requirements.txt
# İçe aktarma adı -> pip paket adı (küçük harf).
PAKET_ADI = {
    "yaml": "pyyaml", "docx": "python-docx", "pypdf": "pypdf", "openpyxl": "openpyxl", "httpx": "httpx",
    "fastapi": "fastapi", "uvicorn": "uvicorn", "pydantic": "fastapi", "starlette": "fastapi",
    "multipart": "python-multipart", "python_multipart": "python-multipart", "pytest": "pytest",
}


def _ucuncu_parti_iceaktarmalar(klasorler: list[Path]) -> dict[str, set[str]]:
    yerel = {"asistan", "scripts", "tests", "kurulum_yardimci", "pdf_yardimci", "conftest"}
    bulunan: dict[str, set[str]] = {}
    for klasor in klasorler:
        for dosya in klasor.rglob("*.py"):
            agac = ast.parse(dosya.read_text(encoding="utf-8"))
            for dugum in ast.walk(agac):
                if isinstance(dugum, ast.Import):
                    adlar = [a.name for a in dugum.names]
                elif isinstance(dugum, ast.ImportFrom) and dugum.level == 0 and dugum.module:
                    adlar = [dugum.module]
                else:
                    continue
                for ad in adlar:
                    ust = ad.split(".")[0]
                    if ust in sys.stdlib_module_names or ust in yerel or ust == "__future__":
                        continue
                    bulunan.setdefault(ust, set()).add(str(dosya.relative_to(KOK)))
    return bulunan


def _gereksinimler() -> set[str]:
    adlar = set()
    for satir in (KOK / "requirements.txt").read_text(encoding="utf-8").splitlines():
        satir = satir.split("#")[0].strip()
        if satir:
            adlar.add(re.split(r"[<>=!~\[ ]", satir)[0].lower())
    return adlar


def test_requirements_her_iceaktarmayi_karsiliyor():
    gerekli = _gereksinimler()
    iceaktarmalar = _ucuncu_parti_iceaktarmalar([KOK / "asistan", KOK / "scripts", KOK / "tests"])
    # playwright sadece isteğe bağlı tarayıcı denemelerinde; kullanıcı PC'sinde gerekmez.
    iceaktarmalar.pop("playwright", None)
    eksik = {ad: sorted(yerler) for ad, yerler in iceaktarmalar.items() if PAKET_ADI.get(ad, ad) not in gerekli}
    assert not eksik, f"requirements.txt'de olmayan paketler: {eksik}"


def test_requirements_fazla_paket_yok():
    kullanilan = {PAKET_ADI.get(ad, ad) for ad in _ucuncu_parti_iceaktarmalar([KOK / "asistan", KOK / "scripts", KOK / "tests"])}
    # python-multipart içe aktarılmaz; FastAPI dosya yükleme (UploadFile/Form) için çalışırken arar.
    kullanilan.add("python-multipart")
    fazla = _gereksinimler() - kullanilan
    assert not fazla, f"requirements.txt'de kullanılmayan paketler: {fazla}"


def test_dosya_yukleme_ucu_python_multipart_istiyor():
    metin = (KOK / "asistan" / "web" / "sunucu.py").read_text(encoding="utf-8")
    assert "UploadFile" in metin or "Form(" in metin


# --------------------------------------------------------------- uçtan uca, alt süreç
def _bos_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _SahteOllama(BaseHTTPRequestHandler):
    kaynak = hedef = ""
    istekler: list[dict] = []

    def log_message(self, *a):
        pass

    def _json(self, veri, kod=200):
        b = json.dumps(veri, ensure_ascii=False).encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == "/api/tags":
            return self._json({"models": [{"name": "qwen2.5:7b-instruct"}]})
        self._json({"models": []} if self.path == "/api/ps" else {"error": "yok"}, 200 if self.path == "/api/ps" else 404)

    def do_POST(self):
        govde = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        type(self).istekler.append(govde)
        son = (govde.get("messages") or [{}])[-1]
        if son.get("role") == "tool":
            mesaj = {"role": "assistant", "content": "Dosyayı Arşiv klasörüne taşıdım."}
        elif "taşı" in son.get("content", ""):
            mesaj = {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "dosya_tasi", "arguments": {"kaynak": self.kaynak, "hedef": self.hedef}}}]}
        else:
            mesaj = {"role": "assistant", "content": "Merhaba Doğukan, buradayım."}
        if not govde.get("stream"):
            return self._json({"message": mesaj, "done": True, "prompt_eval_count": 900})
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        icerik = mesaj["content"]
        for i in range(0, len(icerik), 5):
            self.wfile.write((json.dumps({"message": {"role": "assistant", "content": icerik[i:i + 5]}, "done": False},
                                         ensure_ascii=False) + "\n").encode("utf-8"))
        son_parca = {"message": {"role": "assistant", "content": ""}, "done": True, "prompt_eval_count": 900}
        if mesaj.get("tool_calls"):
            son_parca["message"]["tool_calls"] = mesaj["tool_calls"]
        self.wfile.write((json.dumps(son_parca, ensure_ascii=False) + "\n").encode("utf-8"))


@pytest.fixture
def kurulu_asistan(tmp_path):
    """Kaynağı Türkçe/boşluklu bir 'İndirilenler' klasörüne kopyalar, kurar, config'i bu makineye uyarlar."""
    kaynak = tmp_path / "İndirilenler (1)" / "realckck-main"
    # ZIP'te ne varsa o: sadece kurulumun kopyaladığı ögeler. (PC'de D:\Asistan içinden pytest çalıştırılırsa
    # .venv, veri, ollama_modeller gibi büyük/kişisel klasörler KOPYALANMAZ.)
    kaynak.mkdir(parents=True)
    atla = shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc")
    for ad in ky.KOPYALANACAKLAR:
        oge = KOK / ad
        if oge.is_dir():
            shutil.copytree(oge, kaynak / ad, ignore=atla)
        elif oge.is_file():
            shutil.copy2(oge, kaynak / ad)
    hedef = tmp_path / "D" / "Asistan"
    belgeler = tmp_path / "D" / "Belgeler Ş"
    (belgeler / "Arşiv").mkdir(parents=True)
    (belgeler / "ocak_fatura.txt").write_text("Fatura Ocak — 1.250,00 TL\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(kaynak / "scripts" / "kurulum_yardimci.py"), "kur",
                        "--kaynak", str(kaynak), "--hedef", str(hedef)],
                       capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    for ad in ("kur.bat", "baslat.bat", "model_sec.bat", "config.yaml", "asistan/web/static/index.html"):
        assert (hedef / ad).is_file(), ad

    ollama = ThreadingHTTPServer(("127.0.0.1", 0), _SahteOllama)
    _SahteOllama.kaynak = str(belgeler / "ocak_fatura.txt")
    _SahteOllama.hedef = str(belgeler / "Arşiv" / "ocak_fatura.txt")
    _SahteOllama.istekler = []
    threading.Thread(target=ollama.serve_forever, daemon=True).start()

    port = _bos_port()
    config = hedef / "config.yaml"
    metin = config.read_text(encoding="utf-8")
    metin = re.sub(r"(?m)^izinli_klasorler:(\n  - .*)+", "izinli_klasorler:\n  - " + ky._yaml_tirnak(str(belgeler)), metin)
    metin = metin.replace("http://127.0.0.1:11434", f"http://127.0.0.1:{ollama.server_address[1]}")
    metin = metin.replace("sunucu_port: 8765", f"sunucu_port: {port}")
    config.write_text(metin, encoding="utf-8")
    try:
        yield hedef, belgeler, port
    finally:
        ollama.shutdown()


def test_temiz_kurulumdan_web_arayuzu_ucdan_uca(kurulu_asistan):
    hedef, belgeler, port = kurulu_asistan
    surec = subprocess.Popen([sys.executable, "-m", "asistan.web", "config.yaml", "--tarayici-acma"], cwd=hedef,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                             env={**__import__("os").environ, "PYTHONUTF8": "1"})
    adres = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                ana = httpx.get(adres + "/", timeout=1)
                break
            except httpx.TransportError:
                if surec.poll() is not None:
                    pytest.fail("Sunucu açılmadı:\n" + surec.stdout.read())
                time.sleep(0.1)
        else:
            pytest.fail("Sunucu 10 saniyede açılmadı")
        assert ana.status_code == 200
        anahtar = re.search(r'const ANAHTAR = "([^"]+)"', ana.text).group(1)
        b = {"X-Asistan-Anahtar": anahtar}

        durum = httpx.get(adres + "/api/durum").json()
        assert durum["ollama"] == {"erisilebilir": True, "model_yuklu": True, "hata": None}

        # Anahtarsız POST reddedilir (CSRF koruması kurulu sürümde de açık).
        assert httpx.post(adres + "/api/sohbet", json={"mesaj": "x"}).status_code == 403

        y = httpx.post(adres + "/api/sohbet", json={"mesaj": "Merhaba"}, headers=b, timeout=30).json()
        assert y["cevap"] == "Merhaba Doğukan, buradayım." and y["onay"] is None

        y = httpx.post(adres + "/api/sohbet", json={"mesaj": "ocak_fatura.txt'yi Arşiv'e taşı",
                                                    "sohbet_id": y["sohbet_id"]}, headers=b, timeout=30).json()
        assert y["durum"] == "onay_bekliyor" and y["onay"]["arac"] == "dosya_tasi"
        assert (belgeler / "ocak_fatura.txt").exists(), "onaydan önce dosyaya dokunulmamalı"

        # Akışlı onay ucu (arayüzün kullandığı).
        with httpx.stream("POST", adres + "/api/onay_akis", headers=b, timeout=30,
                          json={"sohbet_id": y["sohbet_id"], "onay_id": y["onay"]["onay_id"], "onay": True}) as r:
            satirlar = [json.loads(s) for s in r.iter_lines() if s.strip()]
        metin = json.dumps(satirlar, ensure_ascii=False)
        assert "Arşiv klasörüne taşıdım" in metin
        assert not (belgeler / "ocak_fatura.txt").exists()
        assert (belgeler / "Arşiv" / "ocak_fatura.txt").read_text(encoding="utf-8").startswith("Fatura Ocak")

        log = (hedef / "logs" / "islem_gecmisi.jsonl").read_text(encoding="utf-8")
        assert '"islem": "dosya_tasi"' in log and '"llm_cagrisi"' in log
        assert list((hedef / "veri" / "sohbetler").glob("*.jsonl")), "sohbet diske yazılmadı"
        # Gerçek OllamaLLM isteği: model adı, num_ctx ve araç tanımları gitti.
        ilk = _SahteOllama.istekler[0]
        assert ilk["model"] == "qwen2.5:7b-instruct" and ilk["options"]["num_ctx"] == 8192 and len(ilk["tools"]) >= 20
    finally:
        surec.terminate()
        try:
            surec.wait(timeout=10)
        except subprocess.TimeoutExpired:
            surec.kill()


def test_kurulu_sunucu_sadece_127_0_0_1_dinliyor(kurulu_asistan):
    """Bu makinenin başka bir yerel adresinden (127.0.0.2) bağlanılamamalı: 0.0.0.0'a bağlanmadığının kanıtı."""
    hedef, _, port = kurulu_asistan
    surec = subprocess.Popen([sys.executable, "-m", "asistan.web", "config.yaml", "--tarayici-acma"], cwd=hedef,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                httpx.get(f"http://127.0.0.1:{port}/api/durum", timeout=1)
                break
            except httpx.TransportError:
                time.sleep(0.1)
        if sys.platform.startswith("linux"):
            with pytest.raises(httpx.TransportError):
                httpx.get(f"http://127.0.0.2:{port}/api/durum", timeout=2)
    finally:
        surec.terminate()
        surec.wait(timeout=10)


def test_donus_kontrol_listesi_var_ve_acik_pc_maddelerini_kapsiyor():
    liste = (KOK / "docs" / "DONUS_KONTROL_LISTESI.md").read_text(encoding="utf-8")
    assert "DONUS_KONTROL_LISTESI.md" in (KOK / "docs" / "KURULUM.md").read_text(encoding="utf-8")
    # NEXT_ACTIONS'ta açık (✅ olmayan) ve "PC'de" geçen her madde numarası listede anılmalı.
    acik_pc = []
    for satir in (KOK / "docs" / "NEXT_ACTIONS.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"(\d+)\. (?!✅)", satir)
        if m and "PC'de" in satir:
            acik_pc.append(m.group(1))
    assert acik_pc
    anilan = set(re.findall(r"#(\d+)", liste)) | {
        n for a, b in re.findall(r"#(\d+)-(\d+)", liste) for n in map(str, range(int(a), int(b) + 1))}
    eksik = [n for n in acik_pc if n not in anilan]
    assert not eksik, f"Dönüş listesinde anılmayan açık PC maddeleri: {eksik}"


# ------------------------------------------------- requirements-dogrulanmis.txt (2026-12-31)
def _dogrulanmis() -> dict[str, str]:
    surumler = {}
    for satir in (KOK / "requirements-dogrulanmis.txt").read_text(encoding="utf-8").splitlines():
        satir = satir.split("#")[0].strip()
        if satir:
            ad, _, surum = satir.partition("==")
            assert surum, f"Kısıt dosyasında sadece == kullanılır: {satir!r}"
            surumler[ad.strip().lower().replace("_", "-")] = surum.strip()
    return surumler


def test_dogrulanmis_surumler_her_dogrudan_paketi_sabitliyor():
    surumler = _dogrulanmis()
    eksik = sorted(ad for ad in _gereksinimler() if ad.replace("_", "-") not in surumler)
    assert not eksik, f"requirements.txt'te olup requirements-dogrulanmis.txt'te sürümü olmayan: {eksik}"


def _surum(s: str) -> tuple[int, ...]:
    return tuple(int(re.match(r"\d+", p).group()) for p in s.split("."))


def test_dogrulanmis_surumler_ascii_ve_alt_sinirlara_uyuyor():
    metin = (KOK / "requirements-dogrulanmis.txt").read_bytes()
    metin.decode("ascii")  # Windows'ta pip yerel kod sayfasıyla okusa da bozulmasın
    surumler = _dogrulanmis()
    for satir in (KOK / "requirements.txt").read_text(encoding="utf-8").splitlines():
        satir = satir.split("#")[0].strip()
        if ">=" in satir:
            ad, alt = (s.strip() for s in satir.split(">="))
            assert _surum(surumler[ad.lower()]) >= _surum(alt), satir


def test_kur_bat_dogrulanmis_surumleri_dener_sonra_en_yeniye_duser():
    satirlar = [s.strip() for s in (KOK / "kur.bat").read_text(encoding="ascii").splitlines()]
    pip = [i for i, s in enumerate(satirlar) if "-m pip install" in s]
    assert len(pip) == 2, pip
    assert satirlar[pip[0]].endswith("-r requirements.txt %KISIT%")
    assert 'set "KISIT=-c requirements-dogrulanmis.txt"' in satirlar[pip[0] - 1]
    assert satirlar[pip[0] + 1] == "if not errorlevel 1 goto paketler_tamam"
    assert satirlar[pip[0] + 2] == "if not defined KISIT goto hata"
    assert satirlar[pip[1]].endswith("-r requirements.txt")
    assert satirlar[pip[1] + 1] == "if errorlevel 1 goto hata"
    assert ":paketler_tamam" in satirlar[pip[1] + 2]


def test_dogrulanmis_surumler_kuruluma_kopyalaniyor():
    from scripts.kurulum_yardimci import KOPYALANACAKLAR
    assert "requirements-dogrulanmis.txt" in KOPYALANACAKLAR


# ------------------------------------------------- son okuma (2027-01-01)
KULLANICI_BELGELERI = [KOK / "README.md", KOK / "docs" / "KURULUM.md", KOK / "docs" / "DONUS_KONTROL_LISTESI.md"]


@pytest.mark.parametrize("belge", KULLANICI_BELGELERI, ids=lambda p: p.name)
def test_kullanici_belgelerinde_komut_py_ya_da_python_ile_baslamiyor(belge):
    # Windows'ta `py`/`python` sistem Python'unu açar; asistanın paketleri sadece .venv içinde.
    # Kullanıcının kopyalayacağı komutlar .venv\Scripts\python.exe ile başlamalı.
    metin = belge.read_text(encoding="utf-8")
    kotu = re.findall(r"`(?:py|python)\s[^`]*`", metin)
    kod_bloklari = re.findall(r"```\n(.*?)```", metin, flags=re.S)
    kotu += [s for b in kod_bloklari for s in b.splitlines() if re.match(r"\s*(py|python)\s", s)]
    assert not kotu, f"{belge.name}: venv dışı Python komutu: {kotu}"


def test_donus_listesi_is_gunu_beklentisi_gercek_aracla_ayni():
    from types import SimpleNamespace

    from asistan.araclar.hesap import tarih_hesapla

    liste = (KOK / "docs" / "DONUS_KONTROL_LISTESI.md").read_text(encoding="utf-8")
    satir = next(s for s in liste.splitlines() if s.startswith("| D7 |"))
    sonuc = tarih_hesapla(SimpleNamespace(ek_tatiller=()), "is_gunu_ekle", "05.03.2027", gun=10)
    assert sonuc["sonuc_tr"] in satir and sonuc["gun_adi"] in satir


def test_donus_listesi_madde_numaralari_sirali():
    liste = (KOK / "docs" / "DONUS_KONTROL_LISTESI.md").read_text(encoding="utf-8")
    for harf in "ABCD":
        numaralar = [int(n) for n in re.findall(rf"^\| {harf}(\d+) \|", liste, flags=re.M)]
        assert numaralar == sorted(numaralar) and len(set(numaralar)) == len(numaralar), (harf, numaralar)
