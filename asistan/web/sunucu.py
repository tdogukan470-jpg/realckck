"""Yerel web arayüzü (FastAPI). SADECE 127.0.0.1'de çalışır.

Uç noktalar (hepsi JSON; POST'lar oturum anahtarı ister):
  GET  /              -> sohbet sayfası (tek HTML, dış kaynak yok, internetsiz çalışır)
  GET  /api/durum     -> model, Ollama erişimi, izinli klasörler, araç listesi
  POST /api/sohbet    -> {sohbet_id?, mesaj}           -> cevap / onay isteği
  POST /api/onay      -> {sohbet_id, onay_id, onay}    -> cevap / sıradaki onay isteği
  POST /api/yeni      -> yeni sohbet
  POST /api/yukle     -> dosya (multipart) -> izinli yükleme klasörüne kopyalanır, tam yolu döner

Güvenlik (değiştirilemez kurallar + tarayıcıya özgü saldırılar):
- Sunucu sadece 127.0.0.1'e bağlanır (config zorlar, `calistir()` tekrar denetler).
- Host başlığı 127.0.0.1:port / localhost:port olmalı -> DNS rebinding engellenir.
- POST'larda `X-Asistan-Anahtar` başlığı zorunlu. Anahtar her açılışta rastgele üretilir ve sadece
  sayfanın içine gömülür. Başka bir web sitesi bu başlığı gönderemez (CORS izni yok) ve sayfayı
  okuyamaz -> kötü niyetli bir sitenin "dosyayı taşı / onayla" isteği atması (CSRF) engellenir.
- Origin başlığı varsa yerel olmalı.
- Sayfa çerçeve içine alınamaz (X-Frame-Options/CSP frame-ancestors) -> onay butonuna tıklatma hilesi yok.
- Model cevapları sayfada HTML olarak değil düz metin olarak gösterilir (dosya içeriğinden gelen
  zararlı HTML çalışmaz).
- Dosya yükleme: ad temizlenir, sadece izinli yükleme klasörüne, ezmeden (_1), en fazla 50 MB.

Gerçek modelle PC'de test EDİLMEDİ; testler MockLLM + TestClient ile.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import unicodedata
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from ..ajan import Ajan, AjanSonucu, BekleyenOnay
from ..baglam import AZAMI_GECMIS_MESAJ, gecmisi_sigdir
from ..araclar import AracKaydi, tum_araclar
from ..araclar.etiketler import arac_etiketi, argumanlari_etiketle
from ..config import Ayarlar
from ..guvenlik import IzinHatasi, guvenli_yol
from ..islem_log import islem_kaydet

STATIK = Path(__file__).parent / "static"
AZAMI_YUKLEME = 50 * 1024 * 1024
AZAMI_MESAJ = 20_000
AZAMI_SOHBET = 50  # bellekte tutulan sohbet sayısı
OZET_KARAKTER = 300

_WINDOWS_YASAK_ADLAR = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {
    f"LPT{i}" for i in range(1, 10)
}


class SohbetIstegi(BaseModel):
    mesaj: str = Field(min_length=1, max_length=AZAMI_MESAJ)
    sohbet_id: str | None = None


class OnayIstegi(BaseModel):
    sohbet_id: str
    onay_id: str
    onay: bool


@dataclass
class Sohbet:
    id: str
    gecmis: list[dict] = field(default_factory=list)  # sistem mesajı hariç
    bekleyen: BekleyenOnay | None = None
    onay_id: str | None = None


def dosya_adi_temizle(ad: str) -> str:
    """Tarayıcıdan gelen dosya adını Windows'ta güvenli bir ada çevirir (Türkçe harfler korunur)."""
    ad = unicodedata.normalize("NFC", ad or "")
    ad = ad.replace("\\", "/").split("/")[-1]  # yol parçalarını at
    ad = re.sub(r'[<>:"|?*\x00-\x1f]', "_", ad)
    ad = ad.strip().strip(".").strip()
    if not ad:
        ad = "dosya"
    kok = ad.split(".")[0].upper()
    if kok in _WINDOWS_YASAK_ADLAR:
        ad = "_" + ad
    if len(ad) > 150:
        nokta = ad.rfind(".")
        uzanti = ad[nokta:] if 0 < nokta and len(ad) - nokta <= 10 else ""
        ad = ad[: 150 - len(uzanti)] + uzanti
    return ad


def _bos_ad(hedef: Path) -> Path:
    if not hedef.exists():
        return hedef
    for i in range(1, 10000):
        aday = hedef.with_name(f"{hedef.stem}_{i}{hedef.suffix}")
        if not aday.exists():
            return aday
    raise FileExistsError(f"Boş ad bulunamadı: {hedef}")


# Bellekte saklanan geçmiş için üst sınır (karakter). Modele giden kısım Ajan.calistir'da ayrıca
# baglam_token'a göre (daha sıkı) kırpılır; burada sadece bellek şişmesin diye kaba bir sınır var.
SAKLANAN_GECMIS_KARAKTER = 60_000


def gecmisi_kirp(mesajlar: list[dict], azami: int = AZAMI_GECMIS_MESAJ) -> list[dict]:
    """Saklanacak geçmiş: en fazla `azami` mesaj, kesim tur (kullanıcı mesajı) sınırında."""
    return gecmisi_sigdir(mesajlar, SAKLANAN_GECMIS_KARAKTER, azami)


def _ozet(deger: Any) -> str:
    try:
        metin = json.dumps(deger, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        metin = str(deger)
    return metin if len(metin) <= OZET_KARAKTER else metin[:OZET_KARAKTER] + "…"


class AsistanSunucu:
    """Sohbet durumunu tutar. Tek kullanıcı, tek GPU: aynı anda tek model çağrısı (kilit)."""

    def __init__(self, ayarlar: Ayarlar, llm, kayit: AracKaydi | None = None):
        self.ayarlar = ayarlar
        self.llm = llm
        self.kayit = kayit if kayit is not None else AracKaydi(tum_araclar())
        onaysiz = set(ayarlar.onaysiz_araclar)
        self.ajan = Ajan(
            llm, self.kayit, ayarlar,
            onay_gerekli=lambda arac: arac.degistirir and arac.ad not in onaysiz,
        )
        self.sohbetler: dict[str, Sohbet] = {}
        self.kilit = threading.Lock()
        self.anahtar = secrets.token_urlsafe(32)

    # --- sohbet durumu ---
    def sohbet_al(self, sohbet_id: str | None) -> Sohbet:
        if sohbet_id and sohbet_id in self.sohbetler:
            return self.sohbetler[sohbet_id]
        s = Sohbet(id=uuid.uuid4().hex)
        self.sohbetler[s.id] = s
        while len(self.sohbetler) > AZAMI_SOHBET:  # en eskisini unut (dict ekleme sırasını korur)
            self.sohbetler.pop(next(iter(self.sohbetler)))
        return s

    def _yanit(self, s: Sohbet, sonuc: AjanSonucu, onceki_kayit_sayisi: int) -> dict:
        s.gecmis = gecmisi_kirp(sonuc.mesajlar)
        araclar = [
            {
                "ad": k.ad,
                "etiket": arac_etiketi(k.ad),
                "argumanlar": k.argumanlar,
                "basarili": k.basarili,
                "hata": k.hata,
                "ozet": _ozet(k.sonuc) if k.basarili else None,
            }
            for k in sonuc.arac_cagrilari[onceki_kayit_sayisi:]
        ]
        onay = None
        if sonuc.durum == "onay_bekliyor" and sonuc.bekleyen is not None:
            s.bekleyen = sonuc.bekleyen
            s.onay_id = uuid.uuid4().hex
            b = sonuc.bekleyen
            argumanlar = b.arac.dogrula(b.cagri.argumanlar)
            onay = {
                "onay_id": s.onay_id,
                "arac": b.cagri.ad,
                "arac_etiketi": arac_etiketi(b.cagri.ad),
                "aciklama": b.arac.aciklama,
                "argumanlar": argumanlar,
                # Kutuda gösterilen: Türkçe parametre adı + okunur değer (ham argümanlar yukarıda).
                "argumanlar_gosterim": argumanlari_etiketle(b.cagri.ad, argumanlar),
                "onizleme": self._onizleme(b.arac, argumanlar),
            }
        else:
            s.bekleyen = None
            s.onay_id = None
        return {
            "sohbet_id": s.id,
            "cevap": sonuc.cevap,
            "durum": sonuc.durum,
            "araclar": araclar,
            "onay": onay,
        }

    def _onizleme(self, arac, argumanlar: dict) -> dict | None:
        """Onay kutusunda 'ne olacak' listesi. Hata verirse onay yine sorulur, hata kutuda görünür
        (araç onaylanınca aynı hatayı verir, hiçbir şey yapmaz)."""
        if arac.onizleme is None:
            return None
        try:
            return arac.onizleme(self.ayarlar, argumanlar)
        except Exception as e:  # önizleme hatası onay akışını bozmasın
            return {"baslik": f"Önizleme hazırlanamadı: {e}", "satirlar": [], "fazlasi": 0, "hata": True}

    def _llm_hatasi(self, s: Sohbet, e: Exception) -> dict:
        islem_kaydet(self.ayarlar, "web:model_hatasi", basarili=False, hata=f"{type(e).__name__}: {e}")
        s.bekleyen = None
        s.onay_id = None
        return {
            "sohbet_id": s.id,
            "cevap": f"Modele ulaşılamadı: {e}",
            "durum": "model_hatasi",
            "araclar": [],
            "onay": None,
        }

    def mesaj_isle(self, istek: SohbetIstegi) -> dict:
        with self.kilit:
            s = self.sohbet_al(istek.sohbet_id)
            gecmis = s.gecmis
            if s.bekleyen is not None:
                # Onay verilmeden yeni mesaj: bekleyen işlem yapılmadı olarak kapanır.
                gecmis = gecmisi_kirp(self.ajan.iptal_et(s.bekleyen))
                s.bekleyen = None
                s.onay_id = None
            try:
                sonuc = self.ajan.calistir(istek.mesaj, gecmis)
            except Exception as e:  # Ollama kapalı vb.: sunucu çökmesin, Türkçe mesaj dönsün
                return self._llm_hatasi(s, e)
            return self._yanit(s, sonuc, 0)

    def onay_isle(self, istek: OnayIstegi) -> dict:
        with self.kilit:
            s = self.sohbetler.get(istek.sohbet_id)
            if s is None or s.bekleyen is None or s.onay_id != istek.onay_id:
                raise HTTPException(409, "Bu onay isteği artık geçerli değil (süresi geçmiş ya da zaten yanıtlanmış).")
            bekleyen = s.bekleyen
            s.bekleyen = None
            s.onay_id = None
            onceki = len(bekleyen.durum.kayitlar)
            islem_kaydet(
                self.ayarlar, "web:onay", basarili=True, arac=bekleyen.cagri.ad,
                onaylandi=istek.onay, argumanlar=bekleyen.cagri.argumanlar,
            )
            try:
                sonuc = self.ajan.devam_et(bekleyen, istek.onay)
            except Exception as e:
                return self._llm_hatasi(s, e)
            return self._yanit(s, sonuc, onceki)

    def dosya_kaydet(self, ad: str, okuyucu) -> Path:
        """Yüklenen dosyayı önce asistanın kendi geçici klasörüne yazar, tamamlanınca izinli
        yükleme klasörüne ezmeden taşır. Yarım kalan yükleme kullanıcının klasörüne düşmez;
        D:\\Asistan\\veri\\gecici içinde '.yarim' olarak kalır (silme yok kuralı)."""
        import shutil

        klasor = guvenli_yol(self.ayarlar.yukleme_klasoru, self.ayarlar)
        temiz_ad = dosya_adi_temizle(ad)
        gecici_dizin = self.ayarlar.veri_dizini / "gecici"
        gecici_dizin.mkdir(parents=True, exist_ok=True)
        gecici = _bos_ad(gecici_dizin / (uuid.uuid4().hex + ".yukleniyor"))
        toplam = 0
        try:
            with open(gecici, "xb") as f:
                while True:
                    parca = okuyucu(1024 * 1024)
                    if not parca:
                        break
                    toplam += len(parca)
                    if toplam > AZAMI_YUKLEME:
                        raise ValueError("Dosya çok büyük (en fazla 50 MB).")
                    f.write(parca)
            klasor.mkdir(parents=True, exist_ok=True)
            hedef = guvenli_yol(_bos_ad(klasor / temiz_ad), self.ayarlar)
            shutil.move(str(gecici), str(hedef))
        except BaseException:
            if gecici.exists():
                gecici.rename(_bos_ad(gecici.with_suffix(".yarim")))
            raise
        islem_kaydet(self.ayarlar, "web:dosya_yukle", basarili=True, hedef=hedef, boyut=toplam)
        return hedef


def _yerel_host_kumesi(port: int) -> set[str]:
    return {f"127.0.0.1:{port}", f"localhost:{port}"}


def uygulama_olustur(ayarlar: Ayarlar, llm, kayit: AracKaydi | None = None) -> FastAPI:
    sunucu = AsistanSunucu(ayarlar, llm, kayit)
    app = FastAPI(title="Asistan", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.sunucu = sunucu
    izinli_hostlar = _yerel_host_kumesi(ayarlar.sunucu_port)
    izinli_originler = {f"http://{h}" for h in izinli_hostlar}

    @app.middleware("http")
    async def guvenlik_katmani(request: Request, call_next):
        host = (request.headers.get("host") or "").lower()
        if host not in izinli_hostlar:
            return JSONResponse({"hata": "Geçersiz Host başlığı."}, status_code=403)
        origin = request.headers.get("origin")
        if origin is not None and origin.lower() not in izinli_originler:
            return JSONResponse({"hata": "Başka siteden gelen istek reddedildi."}, status_code=403)
        if request.method != "GET":
            if not secrets.compare_digest(request.headers.get("x-asistan-anahtar", ""), sunucu.anahtar):
                return JSONResponse({"hata": "Oturum anahtarı geçersiz. Sayfayı yenileyin."}, status_code=403)
        yanit = await call_next(request)
        yanit.headers["X-Frame-Options"] = "DENY"
        yanit.headers["X-Content-Type-Options"] = "nosniff"
        yanit.headers["Referrer-Policy"] = "no-referrer"
        yanit.headers["Cache-Control"] = "no-store"
        yanit.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
            "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        return yanit

    @app.get("/", response_class=HTMLResponse)
    def ana_sayfa():
        html = (STATIK / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(html.replace("__ANAHTAR__", sunucu.anahtar))

    @app.get("/api/durum")
    def durum():
        ollama = {"erisilebilir": None, "model_yuklu": None, "hata": None}
        modeller = getattr(llm, "modeller", None)
        if callable(modeller):
            try:
                yuklu = modeller()
                ollama["erisilebilir"] = True
                ollama["model_yuklu"] = ayarlar.model in yuklu
            except Exception as e:
                ollama["erisilebilir"] = False
                ollama["hata"] = str(e)
        onaysiz = set(ayarlar.onaysiz_araclar)
        return {
            "model": ayarlar.model,
            "ollama": ollama,
            "izinli_klasorler": [str(k) for k in ayarlar.izinli_klasorler],
            "yukleme_klasoru": str(ayarlar.yukleme_klasoru),
            "araclar": [
                {"ad": ad, "etiket": arac_etiketi(ad), "onay_ister": sunucu.kayit.al(ad).degistirir and ad not in onaysiz}
                for ad in sunucu.kayit.adlar()
            ],
        }

    @app.post("/api/sohbet")
    def sohbet(istek: SohbetIstegi):
        return sunucu.mesaj_isle(istek)

    @app.post("/api/onay")
    def onay(istek: OnayIstegi):
        return sunucu.onay_isle(istek)

    @app.post("/api/yeni")
    def yeni():
        with sunucu.kilit:
            return {"sohbet_id": sunucu.sohbet_al(None).id}

    @app.post("/api/yukle")
    def yukle(dosya: UploadFile = File(...)):
        try:
            hedef = sunucu.dosya_kaydet(dosya.filename or "dosya", dosya.file.read)
        except IzinHatasi as e:
            raise HTTPException(403, f"Yükleme klasörü izinli değil: {e}") from e
        except ValueError as e:
            raise HTTPException(413, str(e)) from e
        return {"yol": str(hedef), "ad": hedef.name}

    return app


def calistir(ayar_yolu: str | Path = "config.yaml", tarayici_ac: bool = True) -> None:
    """Gerçek sunucuyu başlatır (Ollama ile). PC'de test EDİLMEDİ."""
    import webbrowser

    import uvicorn

    from ..config import IZINLI_HOSTLAR, ayarlari_yukle
    from ..llm import OllamaLLM

    ayarlar = ayarlari_yukle(ayar_yolu)
    if ayarlar.sunucu_host not in IZINLI_HOSTLAR:  # config zaten zorlar; ikinci kilit
        raise SystemExit("Sunucu sadece 127.0.0.1'e bağlanabilir.")
    llm = OllamaLLM(ayarlar.model, ayarlar.ollama_url, secenekler={"num_ctx": ayarlar.baglam_token})
    app = uygulama_olustur(ayarlar, llm)
    adres = f"http://127.0.0.1:{ayarlar.sunucu_port}/"
    print(f"Asistan açılıyor: {adres}  (kapatmak için bu pencerede Ctrl+C)")
    if tarayici_ac:
        threading.Timer(1.5, lambda: webbrowser.open(adres)).start()
    uvicorn.run(app, host="127.0.0.1", port=ayarlar.sunucu_port, log_level="warning")
