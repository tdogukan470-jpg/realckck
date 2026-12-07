"""Araç döngüsü: kullanıcı mesajı -> model -> (araç çağır -> sonucu modele ver)* -> cevap.

- Model araç çağırmazsa cevabı kullanıcıya döner.
- Bilinmeyen araç / hatalı argüman / izin hatası: modele Türkçe düzeltme mesajı döner, model tekrar dener.
- Art arda `max_hata` tur hatalıysa ya da `max_adim` aşılırsa döngü durur (sonsuz döngü yok).
- Bazı küçük modeller araç çağrısını tool_calls yerine metin olarak yazar
  (```json {...}``` ya da <tool_call>...</tool_call>); bu durum yakalanır.
- Her araç çağrısı işlem loguna yazılır.

Gerçek modelle (Ollama) PC'de test EDİLMEDİ; testler MockLLM ile.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .araclar.kayit import AracKaydi, ArgumanHatasi
from .config import Ayarlar
from .guvenlik import IzinHatasi
from .islem_log import islem_kaydet
from .llm.base import LLM, AracCagrisi, LLMYaniti

VARSAYILAN_SISTEM = (
    "Sen Doğukan'ın kişisel asistanısın. Her zaman Türkçe, kısa ve net cevap ver.\n"
    "Kurallar:\n"
    "- Dosya, klasör, not, Word, Excel veya hesap gerektiren işlerde TAHMİN ETME, uygun aracı çağır.\n"
    "- Hesapları asla kafadan yapma; hesap aracını kullan.\n"
    "- Dosya yolları tam yol olmalı (örnek: D:\\Belgeler\\rapor.docx).\n"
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
class AjanSonucu:
    cevap: str
    mesajlar: list[dict]
    arac_cagrilari: list[AracKaydiSatiri] = field(default_factory=list)
    adim: int = 0
    durum: str = "tamam"  # tamam | adim_siniri | hata_siniri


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
    if len(metin) <= AZAMI_SONUC_KARAKTER:
        return metin
    return metin[:AZAMI_SONUC_KARAKTER] + f"\n...[kısaltıldı, toplam {len(metin)} karakter]"


class Ajan:
    def __init__(
        self,
        llm: LLM,
        kayit: AracKaydi,
        ayarlar: Ayarlar,
        sistem_mesaji: str = VARSAYILAN_SISTEM,
        max_adim: int = 8,
        max_hata: int = 3,
    ):
        self.llm = llm
        self.kayit = kayit
        self.ayarlar = ayarlar
        self.sistem_mesaji = sistem_mesaji
        self.max_adim = max_adim
        self.max_hata = max_hata

    def arac_calistir(self, cagri: AracCagrisi) -> AracKaydiSatiri:
        arac = self.kayit.al(cagri.ad)
        satir = AracKaydiSatiri(ad=cagri.ad, argumanlar=dict(cagri.argumanlar), basarili=False)
        try:
            if arac is None:
                raise ArgumanHatasi(
                    f"Böyle bir araç yok: '{cagri.ad}'. Mevcut araçlar: {', '.join(self.kayit.adlar())}"
                )
            temiz = arac.dogrula(cagri.argumanlar)
            satir.sonuc = arac.fonksiyon(self.ayarlar, **temiz)
            satir.basarili = True
        except ArgumanHatasi as e:
            satir.hata = f"Hatalı araç çağrısı: {e}"
        except IzinHatasi as e:
            satir.hata = f"İzin yok: {e}"
        except FileNotFoundError as e:
            satir.hata = f"Bulunamadı: {e.filename or e}"
        except Exception as e:  # araç hatası döngüyü çökertmesin; modele bildirilir
            satir.hata = f"Araç çalışırken hata: {type(e).__name__}: {e}"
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
        icerik = json.dumps(govde, ensure_ascii=False, default=str)
        return {"role": "tool", "tool_name": satir.ad, "content": _kisalt(icerik)}

    def calistir(self, kullanici_mesaji: str, gecmis: list[dict] | None = None) -> AjanSonucu:
        mesajlar: list[dict] = [{"role": "system", "content": self.sistem_mesaji}]
        mesajlar += [m for m in (gecmis or []) if m.get("role") != "system"]
        mesajlar.append({"role": "user", "content": kullanici_mesaji})
        araclar = self.kayit.ollama_tanimlari() or None
        kayitlar: list[AracKaydiSatiri] = []
        ardisik_hata = 0

        for adim in range(1, self.max_adim + 1):
            yanit = self.llm.sohbet(mesajlar, araclar)
            cagrilar = yanit.arac_cagrilari or icerikten_arac_cagrilari(yanit.icerik, self.kayit)
            if not cagrilar:
                cevap = yanit.icerik.strip() or "(Model boş yanıt verdi.)"
                mesajlar.append({"role": "assistant", "content": cevap})
                return AjanSonucu(cevap, mesajlar, kayitlar, adim, "tamam")

            mesajlar.append(LLMYaniti(icerik="", arac_cagrilari=cagrilar).mesaj())
            tur_hatali = True
            for c in cagrilar:
                satir = self.arac_calistir(c)
                kayitlar.append(satir)
                mesajlar.append(self._arac_mesaji(satir))
                tur_hatali = tur_hatali and not satir.basarili
            ardisik_hata = ardisik_hata + 1 if tur_hatali else 0
            if ardisik_hata >= self.max_hata:
                son = kayitlar[-1].hata
                cevap = f"Bu işi yapamadım: araç çağrıları art arda {ardisik_hata} kez başarısız oldu. Son hata: {son}"
                mesajlar.append({"role": "assistant", "content": cevap})
                return AjanSonucu(cevap, mesajlar, kayitlar, adim, "hata_siniri")

        # Adım sınırı: araçsız son bir çağrıyla modelden elindekini özetlemesini iste.
        mesajlar.append(
            {
                "role": "user",
                "content": "Adım sınırına ulaşıldı. Araç çağırmadan, şu ana kadar yaptıklarını ve sonucu kısaca özetle.",
            }
        )
        yanit = self.llm.sohbet(mesajlar, None)
        cevap = yanit.icerik.strip() or "Adım sınırına ulaşıldı, iş tamamlanamadı."
        mesajlar.append({"role": "assistant", "content": cevap})
        return AjanSonucu(cevap, mesajlar, kayitlar, self.max_adim, "adim_siniri")
