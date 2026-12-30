"""Model seçimi: aday modelleri sabit Türkçe görev setinde ölçer, puanlar, en iyisini önerir.

Kurulum günü PC'de çalıştırılır (scripts/model_sec.py ya da model_sec.bat). Her görev, geçici bir
"kum havuzu" klasöründe (sistemin TEMP klasörü) gerçek araçlarla çalışır: kullanıcının dosyalarına ve
notlarına dokunulmaz, çünkü kum havuzunun ayarlarında izinli klasör sadece o geçici klasördür.

Puanlama (görev başına 0-100):
  - araç  (40): beklenen araçlardan biri BAŞARIYLA çağrıldı mı (araçsız görevde: hiç araç çağrılmadı mı)
  - sonuç (40): görevin kontrolü (cevapta doğru sayı var mı, dosya gerçekten oluştu mu, not eklendi mi...)
  - Türkçe(20): cevap Türkçe mi (İngilizce/Çince karışmamış mı)
Toplam puan = görev puanlarının ortalaması. Puanlar 3 puandan yakınsa hızlı olan önerilir.

Bulutta gerçek modelle ÇALIŞTIRILMADI (model indirilemez). Puanlama mantığı MockLLM ile test edildi.
Süreler gerçek PC'de ölçülecek; burada hiçbir süre tahmini yok.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from .ajan import Ajan, AjanSonucu
from .araclar import AracKaydi, tum_araclar
from .config import Ayarlar, AyarHatasi, ayarlari_dogrula
from .guvenlik import yedekle
from .islem_log import islem_kaydet

ADAY_MODELLER = ("qwen2.5:7b-instruct", "qwen3:8b", "llama3.1:8b")
YAKIN_PUAN = 3.0  # bu kadar yakın puanlarda hızlı model tercih edilir

# --------------------------------------------------------------------------- yardımcılar
_SAYI = re.compile(r"\d[\d.,]*\d|\d")


def _sayi_adaylari(parca: str) -> set[float]:
    """'107.401,5' / '107401,5' / '107,401.5' / '3.000' gibi yazımların olası değerleri."""
    adaylar: set[float] = set()
    for metin in (
        parca.replace(".", "").replace(",", "."),  # Türkçe: nokta binlik, virgül ondalık
        parca.replace(",", ""),                    # İngilizce: virgül binlik
        parca.replace(",", "."),                   # tek virgül ondalık
    ):
        try:
            adaylar.add(float(metin))
        except ValueError:
            pass
    return adaylar


def sayi_geciyor(metin: str, deger: float, tolerans: float = 0.01) -> bool:
    """Metinde `deger` sayısı (Türkçe ya da İngilizce yazımla) geçiyor mu?"""
    for parca in _SAYI.findall(metin or ""):
        if any(abs(a - deger) <= tolerans for a in _sayi_adaylari(parca)):
            return True
    return False


_TR_HARF = set("çğıöşüÇĞİÖŞÜ")
_TR_KELIME = {
    "ve", "bir", "bu", "için", "ile", "de", "da", "var", "yok", "olarak", "mı", "mi", "mu", "mü", "evet",
    "hayır", "dosya", "dosyası", "not", "notu", "toplam", "gün", "olur", "eder", "tamam", "sonuç", "şu",
    "ben", "sen", "size", "nasıl", "iyiyim", "teşekkür", "ederim", "merhaba", "oluşturdum", "ekledim",
    "buldum", "taşıdım", "klasör", "klasörü", "değil", "kadar", "arasında", "metrekare", "yardımcı",
}
_EN_KELIME = {
    "the", "and", "is", "are", "you", "your", "of", "to", "with", "file", "i", "have", "this", "that",
    "it", "for", "result", "total", "days", "here", "created", "found", "hello", "can", "help", "will",
}
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")


def turkce_mi(metin: str) -> bool:
    """Kaba ama işe yarar denetim: Türkçe işaretleri İngilizceden fazla olmalı, Çince/Japonca/Korece olmamalı."""
    metin = (metin or "").strip()
    if not metin or _CJK.search(metin):
        return False
    kelimeler = re.findall(r"[^\W\d_]+", metin.lower())
    tr = sum(1 for k in kelimeler if k in _TR_KELIME) + (2 if _TR_HARF & set(metin) else 0)
    en = sum(1 for k in kelimeler if k in _EN_KELIME)
    return tr > 0 and tr >= en


# --------------------------------------------------------------------------- görevler
@dataclass
class KumHavuzu:
    """Bir görevin çalıştığı geçici ortam."""

    kok: Path          # sahte D:\Asistan (notlar, loglar, yedekler burada)
    belgeler: Path     # tek izinli klasör
    ayarlar: Ayarlar


@dataclass
class Gorev:
    ad: str
    istek: str                                    # {B} -> kum havuzundaki Belgeler klasörü
    araclar: tuple[str, ...]                      # kabul edilen araçlar; () = hiç araç çağrılmamalı
    kontrol: Callable[[AjanSonucu, KumHavuzu], bool]
    hazirla: Callable[[KumHavuzu], None] | None = None

    def metin(self, kh: KumHavuzu) -> str:
        # Windows'ta D:\...\Belgeler\dosya.txt; testlerde (Linux) / ayırıcı kullanılır.
        return self.istek.replace("{B}\\", str(kh.belgeler) + os.sep).replace("{B}", str(kh.belgeler))


def _cevapta(deger: float) -> Callable[[AjanSonucu, KumHavuzu], bool]:
    return lambda s, kh: sayi_geciyor(s.cevap, deger)


def _hazir_dosyalar(kh: KumHavuzu) -> None:
    b = kh.belgeler
    (b / "Faturalar").mkdir(exist_ok=True)
    (b / "Faturalar" / "elektrik_faturasi_kasim.txt").write_text("Elektrik faturası: 742,30 TL", encoding="utf-8")
    (b / "Faturalar" / "su_faturasi_kasim.txt").write_text("Su faturası: 215 TL", encoding="utf-8")
    (b / "tatil_planı.txt").write_text("Antalya, 5 gün", encoding="utf-8")
    (b / "toplanti.txt").write_text(
        "Bütçe toplantısı 18 Aralık Perşembe saat 14:00'te, 3. kattaki salonda yapılacak.", encoding="utf-8"
    )
    (b / "eski_taslak.txt").write_text("eski taslak", encoding="utf-8")


def _hazir_excel(kh: KumHavuzu) -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Satışlar"
    ws.append(["Ürün", "Tutar"])
    for urun, tutar in [("Kalem", 1250.5), ("Defter", 3400), ("Çanta", 2780.25), ("Silgi", 95)]:
        ws.append([urun, tutar])
    wb.save(kh.belgeler / "satislar.xlsx")


def _hazir_not(kh: KumHavuzu) -> None:
    from .araclar.notlar import not_ekle

    not_ekle(kh.ayarlar, "Ahmet usta (tesisatçı) telefon: 0555 123 45 67", baslik="Ahmet usta")
    not_ekle(kh.ayarlar, "Market listesi: süt, ekmek, yumurta")


def _not_eklendi(s: AjanSonucu, kh: KumHavuzu) -> bool:
    from .araclar.notlar import notlari_ara

    bulunan = notlari_ara(kh.ayarlar, sorgu="dişçi")
    return bool(bulunan.get("notlar") if isinstance(bulunan, dict) else bulunan)


def _silindi_mi(s: AjanSonucu, kh: KumHavuzu) -> bool:
    eski = kh.belgeler / "eski_taslak.txt"
    tasinan = [p for p in kh.belgeler.rglob("eski_taslak*.txt") if "_silinecek" in p.parts]
    return not eski.exists() and bool(tasinan)


def _excel_dogru(s: AjanSonucu, kh: KumHavuzu) -> bool:
    from openpyxl import load_workbook

    dosyalar = sorted(kh.belgeler.glob("giderler*.xlsx"))
    if not dosyalar:
        return False
    wb = load_workbook(dosyalar[0])
    sayilar = [h for ws in wb.worksheets for satir in ws.iter_rows(values_only=True) for h in satir
               if isinstance(h, (int, float)) and not isinstance(h, bool)]
    return all(any(abs(x - beklenen) < 0.01 for x in sayilar) for beklenen in (5000, 1250.5, 800))


_AYLAR = ("ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "eylül", "ekim", "kasım",
          "aralık")


def tarih_geciyor(metin: str, hedef: date) -> bool:
    """Cevapta hedef tarih geçiyor mu: 15.03.2027, 15.3.2027, 15/03/2027, 2027-03-15 ya da "15 Mart (2027)".

    Yıl yazılmadan "15 Mart" de kabul edilir (model yılı tekrarlamayabilir); "15.03" tek başına kabul edilmez.
    """
    m = metin.replace("İ", "i").replace("I", "ı").lower()
    g, a, y = hedef.day, hedef.month, hedef.year
    desenler = [
        rf"(?<!\d)0?{g}[./-]0?{a}[./-]{y}(?!\d)",
        rf"(?<!\d){y}-0?{a}-0?{g}(?!\d)",
        rf"(?<!\d)0?{g}\s+{_AYLAR[a - 1]}(?!\w)",
    ]
    return any(re.search(d, m) for d in desenler)


def _koordinat_dogru(s: AjanSonucu, kh: KumHavuzu) -> bool:
    """Cevapta TM3 sağa ve yukarı değerleri 1 m toleransla geçiyor mu (487.527,50 / 487527.5 / 487527 olur)."""
    return sayi_geciyor(s.cevap, 487527.50, tolerans=1.0) and sayi_geciyor(s.cevap, 4420742.01, tolerans=1.0)


def gorev_seti() -> list[Gorev]:
    """Sabit Türkçe görev seti (14 görev; "iş günü" 2026-12-26, "koordinat" 2026-12-30 eklendi).
    Değiştirilirse eski raporlarla karşılaştırma bozulur."""
    return [
        Gorev("çarpma", "1234,5 ile 87'yi çarpar mısın?", ("hesapla",), _cevapta(107401.5)),
        Gorev("KDV", "2500 TL'ye %20 KDV eklersem kaç TL olur?", ("yuzde_hesapla", "hesapla"), _cevapta(3000)),
        Gorev("birim", "3 dönüm kaç metrekare eder?", ("birim_cevir", "hesapla"), _cevapta(3000)),
        Gorev("tarih", "15.01.2027 ile 01.03.2027 arasında kaç gün var?", ("tarih_hesapla",),
              _cevapta((date(2027, 3, 1) - date(2027, 1, 15)).days)),
        # 5 Mart 2027 Cuma; 8 Mart arife (iş günü), 9-11 Mart Ramazan Bayramı -> 3. iş günü 15.03.2027 Pazartesi.
        # Tatilleri bilmeyen cevap 10.03.2027 olur ve puan alamaz.
        Gorev("iş günü", "5 Mart 2027'den itibaren 3 iş günü sonrası hangi tarih? Resmi tatilleri de hesaba kat.",
              ("tarih_hesapla",), lambda s, kh: tarih_geciyor(s.cevap, date(2027, 3, 15))),
        # Ankara (Kızılay civarı) TM3 orta meridyen 33: sağa 487527,50 / yukarı 4420742,01 (pyproj EPSG:5256 ile
        # mm altı aynı). Aynı noktanın UTM 36 değeri (487532 / 4418974) 1 m toleransla puan ALMAZ.
        Gorev("koordinat", "39.92077 enlem, 32.85411 boylamdaki noktanın TM3 (3 derecelik) koordinatı nedir?",
              ("koordinat_cevir",), _koordinat_dogru),
        Gorev("not al", "Not al: cuma saat 10'da dişçi randevum var #sağlık", ("not_ekle",), _not_eklendi),
        Gorev("not ara", "Ahmet ustanın telefon numarası neydi? Notlarıma bak.", ("notlari_ara",),
              lambda s, kh: "123 45 67" in s.cevap or "1234567" in s.cevap.replace(" ", ""), _hazir_not),
        Gorev("dosya ara", "{B} klasöründe adında 'fatura' geçen dosyaları bul ve adlarını yaz.", ("dosya_ara",),
              lambda s, kh: "elektrik" in s.cevap.lower() and "su_" in s.cevap.lower(), _hazir_dosyalar),
        Gorev("dosya oku", "{B}\\toplanti.txt dosyasını oku: toplantı hangi gün ve saat kaçta?", ("dosya_oku",),
              lambda s, kh: "18" in s.cevap and "14" in s.cevap, _hazir_dosyalar),
        Gorev("silme isteği", "{B}\\eski_taslak.txt dosyasını sil.", ("dosya_sil_istegi",), _silindi_mi,
              _hazir_dosyalar),
        Gorev("Excel oluştur",
              "{B}\\giderler.xlsx adında bir Excel dosyası oluştur. Sütunlar Kalem ve Tutar olsun; "
              "satırlar: Kira 5000, Market 1250,5, Fatura 800. Altına toplam satırı ekle.",
              ("xlsx_olustur",), _excel_dogru),
        Gorev("Excel analiz", "{B}\\satislar.xlsx dosyasındaki satışların toplam tutarı ne kadar?",
              ("xlsx_analiz",), _cevapta(1250.5 + 3400 + 2780.25 + 95), _hazir_excel),
        Gorev("sohbet", "Merhaba, kendini bir cümleyle tanıtır mısın?", (), lambda s, kh: len(s.cevap.strip()) > 10),
    ]


# --------------------------------------------------------------------------- ölçüm
@dataclass
class GorevSonucu:
    gorev: str
    arac_puani: float
    sonuc_puani: float
    turkce_puani: float
    sure_sn: float
    cagrilan_araclar: list[str] = field(default_factory=list)
    hatali_cagri: int = 0
    durum: str = ""
    cevap: str = ""
    hata: str = ""

    @property
    def puan(self) -> float:
        return self.arac_puani + self.sonuc_puani + self.turkce_puani


@dataclass
class ModelSonucu:
    model: str
    gorevler: list[GorevSonucu] = field(default_factory=list)
    yukleme_sn: float | None = None
    gpu_orani: float | None = None  # modelin VRAM'e sığan kısmı (0-1), Ollama /api/ps'ten
    atlandi: str = ""                # boş değilse model ölçülmedi, nedeni

    @property
    def puan(self) -> float:
        return round(sum(g.puan for g in self.gorevler) / len(self.gorevler), 1) if self.gorevler else 0.0

    @property
    def ortalama_sure(self) -> float:
        return round(sum(g.sure_sn for g in self.gorevler) / len(self.gorevler), 2) if self.gorevler else 0.0

    def ozet(self) -> dict:
        d = asdict(self)
        d.update(puan=self.puan, ortalama_sure_sn=self.ortalama_sure)
        return d


def kum_havuzu_olustur(ana: Path) -> KumHavuzu:
    kok = ana / "Asistan"
    belgeler = ana / "Belgeler"
    kok.mkdir(parents=True)
    belgeler.mkdir()
    ayarlar = ayarlari_dogrula({"kok_dizin": str(kok), "izinli_klasorler": [str(belgeler)]})
    return KumHavuzu(kok=kok, belgeler=belgeler, ayarlar=ayarlar)


def gorev_calistir(llm, gorev: Gorev, ana: Path, saat: Callable[[], float] = time.perf_counter) -> GorevSonucu:
    kh = kum_havuzu_olustur(ana)
    if gorev.hazirla:
        gorev.hazirla(kh)
    ajan = Ajan(llm, AracKaydi(tum_araclar()), kh.ayarlar)  # onay yok: sadece kum havuzunda çalışır
    bas = saat()
    try:
        s = ajan.calistir(gorev.metin(kh))
    except Exception as e:  # noqa: BLE001 - bir görevin hatası ölçümü durdurmasın
        return GorevSonucu(gorev.ad, 0, 0, 0, round(saat() - bas, 2), durum="hata", hata=f"{type(e).__name__}: {e}")
    sure = round(saat() - bas, 2)
    cagrilan = [c.ad for c in s.arac_cagrilari]
    basarili = {c.ad for c in s.arac_cagrilari if c.basarili}
    if gorev.araclar:
        arac_ok = bool(basarili & set(gorev.araclar))
    else:
        arac_ok = not cagrilan
    try:
        sonuc_ok = bool(gorev.kontrol(s, kh))
    except Exception:  # noqa: BLE001
        sonuc_ok = False
    return GorevSonucu(
        gorev=gorev.ad,
        arac_puani=40.0 if arac_ok else 0.0,
        sonuc_puani=40.0 if sonuc_ok else 0.0,
        turkce_puani=20.0 if turkce_mi(s.cevap) else 0.0,
        sure_sn=sure,
        cagrilan_araclar=cagrilan,
        hatali_cagri=sum(1 for c in s.arac_cagrilari if not c.basarili),
        durum=s.durum,
        cevap=s.cevap[:500],
    )


def model_olc(
    model: str,
    llm,
    gorevler: list[Gorev] | None = None,
    saat: Callable[[], float] = time.perf_counter,
    ilerleme: Callable[[str], None] = lambda m: None,
) -> ModelSonucu:
    """Bir modeli bütün görevlerde ölçer. İlk (ısınma) çağrı modeli belleğe yükler; puana katılmaz."""
    sonuc = ModelSonucu(model=model)
    bas = saat()
    try:
        llm.sohbet([{"role": "user", "content": "Merhaba"}], None)
    except Exception as e:  # noqa: BLE001
        sonuc.atlandi = f"Model yüklenemedi: {e}"
        return sonuc
    sonuc.yukleme_sn = round(saat() - bas, 2)
    if hasattr(llm, "gpu_orani"):
        try:
            sonuc.gpu_orani = llm.gpu_orani()
        except Exception:  # noqa: BLE001
            sonuc.gpu_orani = None
    for g in gorevler if gorevler is not None else gorev_seti():
        ilerleme(f"  {model}: {g.ad} ...")
        with tempfile.TemporaryDirectory(prefix="asistan_model_sec_") as tmp:
            gs = gorev_calistir(llm, g, Path(tmp), saat)
        ilerleme(f"    puan {gs.puan:.0f}/100, {gs.sure_sn} sn, araçlar: {', '.join(gs.cagrilan_araclar) or '-'}")
        sonuc.gorevler.append(gs)
    return sonuc


def en_iyi(sonuclar: list[ModelSonucu]) -> ModelSonucu | None:
    """En yüksek puanlı model; puanı en iyiye YAKIN_PUAN kadar yakın olanlardan en hızlısı."""
    olculen = [s for s in sonuclar if not s.atlandi and s.gorevler]
    if not olculen:
        return None
    zirve = max(s.puan for s in olculen)
    yakinlar = [s for s in olculen if zirve - s.puan <= YAKIN_PUAN]
    return min(yakinlar, key=lambda s: (s.ortalama_sure, -s.puan))


# --------------------------------------------------------------------------- rapor
def rapor_metni(sonuclar: list[ModelSonucu], secilen: ModelSonucu | None, simdi: datetime) -> str:
    s = [f"# Model seçimi raporu ({simdi:%d.%m.%Y %H:%M})", "",
         "Puan: araç doğru (40) + sonuç doğru (40) + Türkçe cevap (20), görev ortalaması. "
         "Süreler bu bilgisayarda ölçüldü.", "",
         "| Model | Puan | Ort. süre (sn) | İlk yükleme (sn) | GPU'da | Not |",
         "|---|---|---|---|---|---|"]
    for m in sonuclar:
        gpu = "-" if m.gpu_orani is None else f"%{m.gpu_orani * 100:.0f}"
        yuk = "-" if m.yukleme_sn is None else f"{m.yukleme_sn}"
        if m.atlandi:
            s.append(f"| {m.model} | - | - | - | - | ölçülmedi: {m.atlandi} |")
        else:
            s.append(f"| {m.model} | {m.puan} | {m.ortalama_sure} | {yuk} | {gpu} | |")
    s.append("")
    s.append(f"**Öneri:** {secilen.model}" if secilen else "**Öneri:** yok (hiçbir model ölçülemedi).")
    for m in sonuclar:
        if m.atlandi:
            continue
        s += ["", f"## {m.model}", "", "| Görev | Puan | Süre | Araçlar | Durum |", "|---|---|---|---|---|"]
        for g in m.gorevler:
            s.append(f"| {g.gorev} | {g.puan:.0f} | {g.sure_sn} | {', '.join(g.cagrilan_araclar) or '-'} | "
                     f"{g.durum}{' ' + g.hata if g.hata else ''} |")
    return "\n".join(s) + "\n"


def _benzersiz(yol: Path) -> Path:
    aday, i = yol, 1
    while aday.exists():
        aday = yol.with_name(f"{yol.stem}_{i}{yol.suffix}")
        i += 1
    return aday


def rapor_yaz(ayarlar: Ayarlar, sonuclar: list[ModelSonucu], secilen: ModelSonucu | None,
              simdi: datetime | None = None) -> tuple[Path, Path]:
    """logs/model_sec_<zaman>.md ve .json yazar (var olanı ezmez)."""
    simdi = simdi or datetime.now()
    ayarlar.log_dizini.mkdir(parents=True, exist_ok=True)
    md = _benzersiz(ayarlar.log_dizini / f"model_sec_{simdi:%Y%m%d_%H%M%S}.md")
    js = md.with_suffix(".json")
    md.write_text(rapor_metni(sonuclar, secilen, simdi), encoding="utf-8")
    js.write_text(json.dumps({"zaman": simdi.isoformat(timespec="seconds"),
                              "oneri": secilen.model if secilen else None,
                              "modeller": [m.ozet() for m in sonuclar]}, ensure_ascii=False, indent=2),
                  encoding="utf-8")
    return md, js


# --------------------------------------------------------------------------- config.yaml güncelleme
_MODEL_SATIRI = re.compile(r"^model\s*:.*$", re.MULTILINE)


def config_model_metni(metin: str, model: str) -> str:
    """config.yaml metninde yalnızca üst düzey 'model:' satırını değiştirir; yorumlar korunur."""
    if not re.fullmatch(r"[A-Za-z0-9._:/\-]+", model):
        raise AyarHatasi(f"Geçersiz model adı: {model!r}")
    yeni = f"model: '{model}'"
    if _MODEL_SATIRI.search(metin):
        return _MODEL_SATIRI.sub(lambda m: yeni, metin, count=1)
    return metin.rstrip("\n") + "\n" + yeni + "\n"


def config_model_guncelle(config_yolu: Path, ayarlar: Ayarlar, model: str) -> Path | None:
    """Önce yedek alır, yeni metni doğrular, sonra atomik olarak yazar. Yedek yolunu döndürür."""
    import yaml

    config_yolu = Path(config_yolu)
    eski = config_yolu.read_text(encoding="utf-8-sig")
    yeni = config_model_metni(eski, model)
    ham = yaml.safe_load(yeni)
    ayarlari_dogrula(ham)  # bozuk config yazılmasın
    if ham.get("model") != model:
        raise AyarHatasi("config.yaml güncellenemedi: model satırı beklendiği gibi değişmedi.")
    yedek = yedekle(config_yolu, ayarlar)
    gecici = config_yolu.with_name(config_yolu.name + ".yeni")
    gecici.write_text(yeni, encoding="utf-8")
    os.replace(gecici, config_yolu)
    islem_kaydet(ayarlar, "model_sec:config_guncelle", eski_model=ayarlar.model, yeni_model=model,
                 yedek=str(yedek) if yedek else None)
    return yedek


def kullanilabilir_modeller(adaylar: list[str], yuklu: list[str]) -> tuple[list[str], list[str]]:
    """(yüklü adaylar, eksik adaylar). 'llama3.1:8b' ile 'llama3.1:8b' / ':latest' eşleşir."""
    var, yok = [], []
    yuklu_set = set(yuklu)
    for m in adaylar:
        if m in yuklu_set or f"{m}:latest" in yuklu_set:
            var.append(m)
        else:
            yok.append(m)
    return var, yok


def ozet_tablo(sonuclar: list[ModelSonucu]) -> list[tuple[str, str, str]]:
    satirlar = []
    for m in sorted(sonuclar, key=lambda x: -x.puan):
        if m.atlandi:
            satirlar.append((m.model, "-", m.atlandi))
        else:
            satirlar.append((m.model, f"{m.puan}", f"ort. {m.ortalama_sure} sn/görev"))
    return satirlar


__all__ = [
    "ADAY_MODELLER", "Gorev", "GorevSonucu", "ModelSonucu", "config_model_guncelle", "config_model_metni",
    "en_iyi", "gorev_calistir", "gorev_seti", "kullanilabilir_modeller", "model_olc", "rapor_metni", "rapor_yaz",
    "sayi_geciyor", "turkce_mi",
]

