"""Araç döngüsü: kullanıcı mesajı -> model -> (araç çağır -> sonucu modele ver)* -> cevap.

- Model araç çağırmazsa cevabı kullanıcıya döner.
- Bilinmeyen araç / hatalı argüman / izin hatası: modele Türkçe düzeltme mesajı döner, model tekrar dener.
- Art arda `max_hata` tur hatalıysa ya da `max_adim` aşılırsa döngü durur (sonsuz döngü yok).
- Bazı küçük modeller araç çağrısını tool_calls yerine metin olarak yazar
  (```json {...}``` ya da <tool_call>...</tool_call>); bu durum yakalanır.
- Her araç çağrısı işlem loguna yazılır.
- Onay: `onay_gerekli(arac)` True dönen (değişiklik yapan) araçlarda döngü DURUR ve
  `durum="onay_bekliyor"` + `bekleyen` döner. Kullanıcı arayüzden onaylar/reddeder,
  `devam_et(bekleyen, onaylandi)` ile döngü kaldığı yerden sürer. Reddedilen araç çalıştırılmaz.

Gerçek modelle (Ollama) PC'de test EDİLMEDİ; testler MockLLM ile.
"""

from __future__ import annotations

import inspect
import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from .araclar.kayit import Arac, AracKaydi, ArgumanHatasi
from .config import Ayarlar
from .guvenlik import IzinHatasi
from .islem_log import islem_kaydet
from .llm.base import LLM, AracCagrisi, LLMYaniti
from .llm.olcum import olculu_cagir

VARSAYILAN_SISTEM = (
    "Sen Doğukan'ın kişisel asistanısın. Her zaman Türkçe, kısa ve net cevap ver.\n"
    "Kurallar:\n"
    "- Dosya, klasör, not, Word, Excel veya hesap gerektiren işlerde TAHMİN ETME, uygun aracı çağır.\n"
    "- Hesapları asla kafadan yapma; hesap aracını kullan.\n"
    "- Bir belgeyi özetlemen istenirse belge_ozetle aracını kullan (dosya_oku uzun belgede yetmez).\n"
    "- Dosya yolları tam yol olmalı (örnek: D:\\Belgeler\\rapor.docx).\n"
    "- Tarih: 'bugün', 'dün', 2026-12-09 ya da 09.12.2026.\n"
    "- Dosya silemezsin. Silinmesi istenen dosyalar _silinecek klasörüne taşınır.\n"
    "- Bir araç hata verirse hatayı oku, düzelterek tekrar dene ya da kullanıcıya açıkla.\n"
    "- Bilmediğin bir şeyi uydurma; emin değilsen söyle."
)

AZAMI_SONUC_KARAKTER = 6000


@dataclass
class AracKaydiSatiri:
    ad: str
    argumanlar: dict
    basarili: bool
    sonuc: Any = None
    hata: str | None = None


@dataclass
class _Durum:
    """Döngünün ara durumu (onay beklerken saklanır)."""

    mesajlar: list[dict]
    kayitlar: list[AracKaydiSatiri] = field(default_factory=list)
    adim: int = 0
    ardisik_hata: int = 0
    tur_hatali: bool = True


@dataclass
class BekleyenOnay:
    """Kullanıcı onayı bekleyen araç çağrısı. `kalan`: aynı turda ondan sonra gelen çağrılar."""

    cagri: AracCagrisi
    arac: Arac
    kalan: list[AracCagrisi]
    durum: _Durum


@dataclass
class AjanSonucu:
    cevap: str
    mesajlar: list[dict]
    arac_cagrilari: list[AracKaydiSatiri] = field(default_factory=list)
    adim: int = 0
    durum: str = "tamam"  # tamam | adim_siniri | hata_siniri | onay_bekliyor
    bekleyen: BekleyenOnay | None = None

REDDEDILDI_MESAJI = (
    "Kullanıcı bu işlemi ONAYLAMADI, işlem yapılmadı. Aynı işlemi tekrar deneme; "
    "kullanıcıya yapılmadığını kısaca söyle."
)


_KOD_BLOGU = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)
_TOOL_CALL_ETIKETI = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL)


def icerikten_arac_cagrilari(icerik: str, kayit: AracKaydi) -> list[AracCagrisi]:
    """Model araç çağrısını düz metin olarak yazdıysa yakala. Emin değilse boş liste döner.

    Yanlış pozitif olmasın diye: metnin TAMAMI çağrı olmalı (etiket hariç) ve araç adı kayıtlı olmalı.
    """
    metin = (icerik or "").strip()
    if not metin:
        return []
    parcalar = _TOOL_CALL_ETIKETI.findall(metin)
    if parcalar:
        if _TOOL_CALL_ETIKETI.sub("", metin).strip():
            return []
    else:
        m = _KOD_BLOGU.match(metin)
        parcalar = [m.group(1) if m else metin]
    sonuc: list[AracCagrisi] = []
    for p in parcalar:
        try:
            veri = json.loads(p)
        except json.JSONDecodeError:
            return []
        ogeler = veri if isinstance(veri, list) else [veri]
        for o in ogeler:
            if not isinstance(o, dict):
                return []
            if isinstance(o.get("function"), dict):
                o = o["function"]
            ad = o.get("name")
            arg = o.get("arguments", o.get("parameters", {}))
            if isinstance(arg, str):
                try:
                    arg = json.loads(arg)
                except json.JSONDecodeError:
                    return []
            if not isinstance(ad, str) or ad not in kayit or not isinstance(arg, dict):
                return []
            sonuc.append(AracCagrisi(ad=ad, argumanlar=arg))
    return sonuc


def _kisalt(metin: str) -> str:
    """Son çare: düz metni keser (yapı bilinmiyorsa)."""
    if len(metin) <= AZAMI_SONUC_KARAKTER:
        return metin
    return metin[:AZAMI_SONUC_KARAKTER] + f"\n...[kısaltıldı, toplam {len(metin)} karakter]"


def _json(deger: Any) -> str:
    return json.dumps(deger, ensure_ascii=False, default=str)


_KISA_METIN = re.compile(r" \.\.\.\[kısaltıldı: (\d+) karakterin ilk \d+ karakteri\]$")


def _isaret_mi(x: Any) -> bool:
    return isinstance(x, str) and x.startswith("...[") and "öğe daha var" in x


def _adaylar(deger: Any, yol: tuple = ()):
    """İç içe yapıdaki kısaltılabilir parçalar: (tür, boyut, yol). Tür: 'liste' | 'metin'."""
    if isinstance(deger, str) and len(deger) > 200:
        yield ("metin", len(deger), yol)
    elif isinstance(deger, list):
        if sum(1 for x in deger if not _isaret_mi(x)) > 1:
            yield ("liste", len(_json(deger)), yol)
        for i, v in enumerate(deger):
            yield from _adaylar(v, yol + (i,))
    elif isinstance(deger, dict):
        for k, v in deger.items():
            yield from _adaylar(v, yol + (k,))


def _kisaltilacak(deger: Any) -> tuple | None:
    """Önce çok öğeli (>10) en büyük liste yarıya iner (öğe listeleri), yoksa en uzun metin
    kısalır (az sayıda uzun not/metin: hepsi görünsün, her biri kısalsın), yoksa kalan liste."""
    adaylar = list(_adaylar(deger))
    if not adaylar:
        return None

    def oge_sayisi(yol: tuple) -> int:
        d = deger
        for k in yol:
            d = d[k]
        return len(d)

    uzun_listeler = [a for a in adaylar if a[0] == "liste" and oge_sayisi(a[2]) > 10]
    metinler = [a for a in adaylar if a[0] == "metin"]
    for grup in (uzun_listeler, metinler, adaylar):
        if grup:
            return max(grup, key=lambda a: a[1])[2]
    return None


def sonucu_sigdir(govde: dict, sinir: int = AZAMI_SONUC_KARAKTER) -> str:
    """Araç sonucunu modele GEÇERLİ JSON olarak sığdırır.

    Düz kesme JSON'u bozar ve sondaki alanları (örn. "devami_var") sessizce yok eder; model
    eksik veriyi tam sanar. Burada en uzun listeler/metinler adım adım yarıya indirilir, nereden
    ne kadar atıldığı yazılır ve en üste bir uyarı eklenir.
    """
    metin = _json(govde)
    if len(metin) <= sinir:
        return metin
    kopya = json.loads(metin)
    for _ in range(60):
        yol = _kisaltilacak(kopya)
        if yol is None:
            break
        ebeveyn: Any = kopya
        for k in yol[:-1]:
            ebeveyn = ebeveyn[k]
        anahtar = yol[-1]
        deger = ebeveyn[anahtar]
        if isinstance(deger, str):
            m = _KISA_METIN.search(deger)
            asil_uzunluk = int(m.group(1)) if m else len(deger)
            govde_metni = deger[: m.start()] if m else deger
            yari = max(100, len(govde_metni) // 2)
            ebeveyn[anahtar] = (govde_metni[:yari]
                                + f" ...[kısaltıldı: {asil_uzunluk} karakterin ilk {yari} karakteri]")
        else:
            ozgun = [x for x in deger if not _isaret_mi(x)]
            onceki = 0
            if len(ozgun) < len(deger):
                m = re.search(r"(\d+) öğe", deger[-1])
                onceki = int(m.group(1)) if m else 0
            yari = max(1, len(ozgun) // 2)
            atilan = len(ozgun) - yari + onceki
            ebeveyn[anahtar] = ozgun[:yari] + [f"...[{atilan} öğe daha var, sığmadığı için gösterilmedi]"]
        kopya.pop("uyari", None)
        kopya = {"uyari": ("Sonuç modele sığmadığı için kısaltıldı. Eksik kısmı uydurma; gerekirse daha dar "
                           "bir arama/aralık iste ya da kullanıcıya eksik olduğunu söyle."), **kopya}
        metin = _json(kopya)
        if len(metin) <= sinir:
            return metin
    return _kisalt(metin)


def _ilerleme_alir(fonksiyon: Callable) -> bool:
    try:
        return "ilerleme" in inspect.signature(fonksiyon).parameters
    except (TypeError, ValueError):
        return False


class Ajan:
    def __init__(
        self,
        llm: LLM,
        kayit: AracKaydi,
        ayarlar: Ayarlar,
        sistem_mesaji: str = VARSAYILAN_SISTEM,
        max_adim: int = 8,
        max_hata: int = 3,
        onay_gerekli: Callable[[Arac], bool] | None = None,
        ek_sistem: Callable[[], str] | None = None,
        metin_akisi: bool = True,
    ):
        self.llm = llm
        self.kayit = kayit
        self.ayarlar = ayarlar
        self.sistem_mesaji = sistem_mesaji
        self.max_adim = max_adim
        self.max_hata = max_hata
        # None: hiçbir araç onay istemez (eski davranış, testler/komut satırı için).
        self.onay_gerekli = onay_gerekli
        # Her yeni kullanıcı mesajında sistem mesajına eklenecek metin (örn. kalıcı hafıza).
        # Hata verirse sohbet durmaz, sadece eklenmez.
        self.ek_sistem = ek_sistem
        # Canlı gösterim için olay dinleyicisi (sadece calistir/devam_et süresince; web akışı).
        # Olaylar: {"tur": "adim", "no"} model çağrısı başladı · {"tur": "metin", "parca"} cevap parçası ·
        # {"tur": "arac_basladi"/"arac_bitti", "ad", ...} · {"tur": "ilerleme", "ad", "metin"}.
        self._olay: Callable[[dict], None] | None = None
        # False: dinleyici olsa da modelden parça parça metin istenmez (config `akis_yanit: false`).
        self.metin_akisi = metin_akisi

    def _bildir(self, olay: dict) -> None:
        """Dinleyici hata verse de (örn. tarayıcı bağlantısı koptu) iş durmaz."""
        if self._olay is None:
            return
        try:
            self._olay(olay)
        except Exception:
            pass

    def _akis(self) -> Callable[[str], None] | None:
        if self._olay is None or not self.metin_akisi:
            return None
        return lambda parca: self._bildir({"tur": "metin", "parca": parca})

    def _dinleyerek(self, olay: Callable[[dict], None] | None, is_: Callable[[], AjanSonucu]) -> AjanSonucu:
        onceki = self._olay
        self._olay = olay
        try:
            return is_()
        finally:
            self._olay = onceki

    def arac_calistir(self, cagri: AracCagrisi) -> AracKaydiSatiri:
        arac = self.kayit.al(cagri.ad)
        satir = AracKaydiSatiri(ad=cagri.ad, argumanlar=dict(cagri.argumanlar), basarili=False)
        try:
            if arac is None:
                raise ArgumanHatasi(
                    f"Böyle bir araç yok: '{cagri.ad}'. Mevcut araçlar: {', '.join(self.kayit.adlar())}"
                )
            temiz = arac.dogrula(cagri.argumanlar)
            self._bildir({"tur": "arac_basladi", "ad": cagri.ad})
            ek: dict[str, Any] = {}
            if arac.llm_gerekir:  # örn. belge_ozetle: modeli kendi içinde ayrı, kısa çağrılarla kullanır
                ek["llm"] = self.llm
            if self._olay is not None and _ilerleme_alir(arac.fonksiyon):
                # Model bu parametreyi veremez (şemada yok -> "bilinmeyen parametre").
                ek["ilerleme"] = lambda metin, _ad=cagri.ad: self._bildir(
                    {"tur": "ilerleme", "ad": _ad, "metin": str(metin)})
            satir.sonuc = arac.fonksiyon(self.ayarlar, **ek, **temiz)
            satir.basarili = True
        except ArgumanHatasi as e:
            satir.hata = f"Hatalı araç çağrısı: {e}"
        except IzinHatasi as e:
            satir.hata = f"İzin yok: {e}"
        except FileNotFoundError as e:
            satir.hata = f"Bulunamadı: {e.filename or e}"
        except Exception as e:  # araç hatası döngüyü çökertmesin; modele bildirilir
            satir.hata = f"Araç çalışırken hata: {type(e).__name__}: {e}"
        self._bildir({"tur": "arac_bitti", "ad": cagri.ad, "basarili": satir.basarili})
        islem_kaydet(
            self.ayarlar,
            f"arac:{cagri.ad}",
            basarili=satir.basarili,
            argumanlar=satir.argumanlar,
            **({"hata": satir.hata} if satir.hata else {}),
        )
        return satir

    def _arac_mesaji(self, satir: AracKaydiSatiri) -> dict:
        if satir.basarili:
            govde = {"basarili": True, "sonuc": satir.sonuc}
        else:
            govde = {"basarili": False, "hata": satir.hata}
        return {"role": "tool", "tool_name": satir.ad, "content": sonucu_sigdir(govde)}

    def _onay_gerekir(self, cagri: AracCagrisi) -> Arac | None:
        """Onay gerekiyorsa aracı döndür. Bilinmeyen araç / hatalı argümanda onay sorulmaz
        (zaten çalışmayacak; hata doğrudan modele döner)."""
        if self.onay_gerekli is None:
            return None
        arac = self.kayit.al(cagri.ad)
        if arac is None:
            return None
        try:
            arac.dogrula(cagri.argumanlar)
        except ArgumanHatasi:
            return None
        return arac if self.onay_gerekli(arac) else None

    def _cagrilari_isle(self, d: _Durum, cagrilar: list[AracCagrisi]) -> AjanSonucu | None:
        for i, c in enumerate(cagrilar):
            arac = self._onay_gerekir(c)
            if arac is not None:
                bekleyen = BekleyenOnay(cagri=c, arac=arac, kalan=list(cagrilar[i + 1 :]), durum=d)
                return AjanSonucu(
                    cevap="", mesajlar=d.mesajlar, arac_cagrilari=d.kayitlar, adim=d.adim,
                    durum="onay_bekliyor", bekleyen=bekleyen,
                )
            satir = self.arac_calistir(c)
            d.kayitlar.append(satir)
            d.mesajlar.append(self._arac_mesaji(satir))
            d.tur_hatali = d.tur_hatali and not satir.basarili
        d.ardisik_hata = d.ardisik_hata + 1 if d.tur_hatali else 0
        if d.ardisik_hata >= self.max_hata:
            son = d.kayitlar[-1].hata
            cevap = f"Bu işi yapamadım: araç çağrıları art arda {d.ardisik_hata} kez başarısız oldu. Son hata: {son}"
            d.mesajlar.append({"role": "assistant", "content": cevap})
            return AjanSonucu(cevap, d.mesajlar, d.kayitlar, d.adim, "hata_siniri")
        return None

    def _dongu(self, d: _Durum, kalan: list[AracCagrisi] | None = None) -> AjanSonucu:
        araclar = self.kayit.ollama_tanimlari() or None
        if kalan is not None:
            sonuc = self._cagrilari_isle(d, kalan)
            if sonuc is not None:
                return sonuc
        while d.adim < self.max_adim:
            d.adim += 1
            self._bildir({"tur": "adim", "no": d.adim})
            yanit = olculu_cagir(self.llm, self.ayarlar, d.mesajlar, araclar, "ajan", akis=self._akis())
            cagrilar = yanit.arac_cagrilari or icerikten_arac_cagrilari(yanit.icerik, self.kayit)
            if not cagrilar:
                cevap = yanit.icerik.strip() or "(Model boş yanıt verdi.)"
                d.mesajlar.append({"role": "assistant", "content": cevap})
                return AjanSonucu(cevap, d.mesajlar, d.kayitlar, d.adim, "tamam")
            d.mesajlar.append(LLMYaniti(icerik="", arac_cagrilari=cagrilar).mesaj())
            d.tur_hatali = True
            sonuc = self._cagrilari_isle(d, cagrilar)
            if sonuc is not None:
                return sonuc

        # Adım sınırı: araçsız son bir çağrıyla modelden elindekini özetlemesini iste.
        d.mesajlar.append(
            {
                "role": "user",
                "content": "Adım sınırına ulaşıldı. Araç çağırmadan, şu ana kadar yaptıklarını ve sonucu kısaca özetle.",
            }
        )
        self._bildir({"tur": "adim", "no": d.adim + 1})
        yanit = olculu_cagir(self.llm, self.ayarlar, d.mesajlar, None, "ajan_adim_siniri", akis=self._akis())
        cevap = yanit.icerik.strip() or "Adım sınırına ulaşıldı, iş tamamlanamadı."
        d.mesajlar.append({"role": "assistant", "content": cevap})
        return AjanSonucu(cevap, d.mesajlar, d.kayitlar, self.max_adim, "adim_siniri")

    def calistir(self, kullanici_mesaji: str, gecmis: list[dict] | None = None,
                 olay: Callable[[dict], None] | None = None) -> AjanSonucu:
        return self._dinleyerek(olay, lambda: self._calistir(kullanici_mesaji, gecmis))

    def _calistir(self, kullanici_mesaji: str, gecmis: list[dict] | None) -> AjanSonucu:
        sistem = self.sistem_mesaji
        if self.ek_sistem is not None:
            try:
                ek = self.ek_sistem()
            except Exception as e:  # hafıza okunamasa da sohbet sürsün
                islem_kaydet(self.ayarlar, "ajan:ek_sistem_hatasi", basarili=False, hata=f"{type(e).__name__}: {e}")
                ek = ""
            if ek:
                sistem = sistem + "\n\n" + ek
        mesajlar: list[dict] = [{"role": "system", "content": sistem}]
        # Geçmiş karakter bütçesine sığdırılır (eski araç sonuçları önce kısalır/çıkar, metin korunur).
        from .baglam import gecmis_butcesi, gecmisi_sigdir  # döngüsel içe aktarma olmasın diye burada

        mesajlar += gecmisi_sigdir(gecmis or [], gecmis_butcesi(getattr(self.ayarlar, "baglam_token", 8192)))
        mesajlar.append({"role": "user", "content": kullanici_mesaji})
        return self._dongu(_Durum(mesajlar=mesajlar))

    def _reddet(self, d: _Durum, cagri: AracCagrisi, neden: str) -> None:
        satir = AracKaydiSatiri(ad=cagri.ad, argumanlar=dict(cagri.argumanlar), basarili=False, hata=neden)
        islem_kaydet(self.ayarlar, f"arac:{cagri.ad}", basarili=False, argumanlar=satir.argumanlar,
                     reddedildi=True, hata=neden)
        d.kayitlar.append(satir)
        d.mesajlar.append(self._arac_mesaji(satir))

    def devam_et(self, bekleyen: BekleyenOnay, onaylandi: bool,
                 olay: Callable[[dict], None] | None = None) -> AjanSonucu:
        """Onay bekleyen çağrıyı kullanıcının kararıyla sonuçlandır ve döngüye devam et."""
        return self._dinleyerek(olay, lambda: self._devam_et(bekleyen, onaylandi))

    def _devam_et(self, bekleyen: BekleyenOnay, onaylandi: bool) -> AjanSonucu:
        d = bekleyen.durum
        if onaylandi:
            satir = self.arac_calistir(bekleyen.cagri)
            d.kayitlar.append(satir)
            d.mesajlar.append(self._arac_mesaji(satir))
            d.tur_hatali = d.tur_hatali and not satir.basarili
        else:
            # Reddetmek bir "hata" değil: hata sayacını artırmasın.
            self._reddet(d, bekleyen.cagri, REDDEDILDI_MESAJI)
            d.tur_hatali = False
        return self._dongu(d, kalan=bekleyen.kalan)

    def iptal_et(self, bekleyen: BekleyenOnay) -> list[dict]:
        """Onay beklerken kullanıcı yeni mesaj yazdı: bekleyen ve kalan çağrılar yapılmadı olarak
        kapatılır (model çağrılmaz). Geçmiş tutarlı kalsın diye mesaj listesini döndürür."""
        d = bekleyen.durum
        for c in [bekleyen.cagri, *bekleyen.kalan]:
            self._reddet(d, c, "Kullanıcı onay vermeden yeni mesaj yazdı; işlem yapılmadı.")
        return d.mesajlar
