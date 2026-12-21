"""Sohbetlerin diske kaydı: D:\\Asistan\\veri\\sohbetler\\

Her sohbet iki dosya:
  <id>.jsonl        Ekranda görünen akış (kullanıcı mesajı, asistan cevabı, araç, onay kararı).
                    SADECE EKLEME yapılır, hiç yeniden yazılmaz -> hiçbir mesaj kaybolmaz.
                    Elektrik kesilirse en fazla son satır yarım kalır; okurken atlanır.
  <id>.baglam.json  Modele gidecek geçmiş (zaten kırpılmış, türetilmiş durum). Her turda geçici
                    dosyaya yazılıp os.replace ile yerine konur (yarım dosya oluşmaz).

Silme yok: `arsivle` iki dosyayı `sohbetler\\arsiv\\` altına TAŞIR (ezmeden). Arşivdekiler listede
görünmez, dosyalar durur.

Bu klasör kok_dizin (D:\\Asistan) içinde olduğu için dosya araçlarına (modele) kapalıdır.
Hiçbir şey internete gönderilmez. Windows PC'de test EDİLMEDİ (Linux'ta pytest ile).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

ID_DESENI = re.compile(r"^[0-9a-f]{32}$")
BASLIK_KARAKTER = 60
AZAMI_LISTE = 50
AZAMI_GORUNUM = 300  # sayfaya gönderilen son akış öğesi sayısı (dosyada hepsi durur)
YENIDEN_BASLATMA_MESAJI = "Asistan yeniden başlatıldı; bu işlem onaylanmadı ve YAPILMADI."


def yeni_kimlik() -> str:
    return uuid.uuid4().hex


def kimlik_gecerli_mi(sohbet_id: Any) -> bool:
    return isinstance(sohbet_id, str) and bool(ID_DESENI.match(sohbet_id))


def _simdi() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _bos_ad(hedef: Path) -> Path:
    if not hedef.exists():
        return hedef
    for i in range(1, 10000):
        aday = hedef.with_name(f"{hedef.stem}_{i}{hedef.suffix}")
        if not aday.exists():
            return aday
    raise FileExistsError(f"Boş ad bulunamadı: {hedef}")


def yarim_cagrilari_kapat(mesajlar: list[dict], neden: str = YENIDEN_BASLATMA_MESAJI) -> list[dict]:
    """Onay beklerken sunucu kapandıysa geçmişte cevapsız araç çağrısı kalır. Model tutarlı bir
    geçmiş görsün diye her cevapsız çağrıya 'yapılmadı' sonucu eklenir. Girdi değişmez."""
    sonuc: list[dict] = []
    i = 0
    while i < len(mesajlar):
        m = mesajlar[i]
        sonuc.append(m)
        i += 1
        cagrilar = m.get("tool_calls") if m.get("role") == "assistant" else None
        if not cagrilar:
            continue
        cevaplar = 0
        while i < len(mesajlar) and mesajlar[i].get("role") == "tool":
            sonuc.append(mesajlar[i])
            cevaplar += 1
            i += 1
        for c in cagrilar[cevaplar:]:
            ad = ((c or {}).get("function") or {}).get("name", "")
            govde = {"basarili": False, "hata": neden}
            sonuc.append({"role": "tool", "tool_name": ad, "content": json.dumps(govde, ensure_ascii=False)})
    return sonuc


class SohbetDeposu:
    def __init__(self, veri_dizini: Path):
        self.dizin = Path(veri_dizini) / "sohbetler"
        self.arsiv_dizini = self.dizin / "arsiv"

    # --- yollar ---
    def _akis_yolu(self, sohbet_id: str) -> Path:
        if not kimlik_gecerli_mi(sohbet_id):
            raise ValueError("Geçersiz sohbet kimliği.")
        return self.dizin / f"{sohbet_id}.jsonl"

    def _baglam_yolu(self, sohbet_id: str) -> Path:
        if not kimlik_gecerli_mi(sohbet_id):
            raise ValueError("Geçersiz sohbet kimliği.")
        return self.dizin / f"{sohbet_id}.baglam.json"

    def var_mi(self, sohbet_id: str) -> bool:
        return kimlik_gecerli_mi(sohbet_id) and self._akis_yolu(sohbet_id).is_file()

    # --- yazma ---
    def akisa_ekle(self, sohbet_id: str, ogeler: list[dict]) -> None:
        """Akış dosyasına satır ekler (asla yeniden yazmaz)."""
        if not ogeler:
            return
        yol = self._akis_yolu(sohbet_id)
        self.dizin.mkdir(parents=True, exist_ok=True)
        satirlar = "".join(
            json.dumps({"zaman": _simdi(), **o}, ensure_ascii=False, default=str) + "\n" for o in ogeler
        )
        with open(yol, "a", encoding="utf-8", newline="\n") as f:
            f.write(satirlar)
            f.flush()
            os.fsync(f.fileno())

    def baglam_kaydet(self, sohbet_id: str, gecmis: list[dict]) -> None:
        yol = self._baglam_yolu(sohbet_id)
        self.dizin.mkdir(parents=True, exist_ok=True)
        gecici = yol.with_name(f"{yol.name}.{uuid.uuid4().hex[:8]}.yaziliyor")
        veri = {"surum": 1, "guncelleme": _simdi(), "gecmis": gecmis}
        with open(gecici, "x", encoding="utf-8", newline="\n") as f:
            json.dump(veri, f, ensure_ascii=False, default=str)
            f.flush()
            os.fsync(f.fileno())
        # Windows'ta virüs tarayıcı dosyayı kısa süre tutabilir: birkaç kez dene.
        for deneme in range(5):
            try:
                os.replace(gecici, yol)
                return
            except PermissionError:
                if deneme == 4:
                    raise
                time.sleep(0.1 * (deneme + 1))

    # --- okuma ---
    def akisi_oku(self, sohbet_id: str) -> list[dict]:
        yol = self._akis_yolu(sohbet_id)
        if not yol.is_file():
            return []
        ogeler: list[dict] = []
        with open(yol, encoding="utf-8", errors="replace") as f:
            for satir in f:
                satir = satir.strip()
                if not satir:
                    continue
                try:
                    o = json.loads(satir)
                except json.JSONDecodeError:
                    continue  # yarım kalmış satır (elektrik kesintisi vb.)
                if isinstance(o, dict):
                    ogeler.append(o)
        return ogeler

    def baglam_oku(self, sohbet_id: str) -> list[dict]:
        yol = self._baglam_yolu(sohbet_id)
        try:
            veri = json.loads(yol.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            return []
        gecmis = veri.get("gecmis") if isinstance(veri, dict) else None
        if not isinstance(gecmis, list):
            return []
        temiz = [m for m in gecmis if isinstance(m, dict) and m.get("role") in ("user", "assistant", "tool")]
        return yarim_cagrilari_kapat(temiz)

    def _ozet(self, yol: Path) -> dict | None:
        sohbet_id = yol.name[: -len(".jsonl")]
        if not kimlik_gecerli_mi(sohbet_id):
            return None
        baslik = ""
        baslangic = None
        sayi = 0
        try:
            with open(yol, encoding="utf-8", errors="replace") as f:
                for satir in f:
                    try:
                        o = json.loads(satir)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(o, dict):
                        continue
                    if baslangic is None:
                        baslangic = o.get("zaman")
                    if o.get("tur") in ("kullanici", "asistan"):
                        sayi += 1
                    if not baslik and o.get("tur") == "kullanici":
                        baslik = " ".join(str(o.get("metin", "")).split())
            guncelleme = datetime.fromtimestamp(yol.stat().st_mtime).isoformat(timespec="seconds")
        except OSError:
            return None
        if len(baslik) > BASLIK_KARAKTER:
            baslik = baslik[: BASLIK_KARAKTER - 1] + "…"
        return {
            "sohbet_id": sohbet_id,
            "baslik": baslik or "(başlıksız sohbet)",
            "baslangic": baslangic,
            "guncelleme": guncelleme,
            "mesaj_sayisi": sayi,
            "_mtime": yol.stat().st_mtime_ns,
        }

    def listele(self, azami: int = AZAMI_LISTE) -> list[dict]:
        """Arşivlenmemiş sohbetler, en son güncellenen önce."""
        if not self.dizin.is_dir():
            return []
        ozetler = [o for y in self.dizin.glob("*.jsonl") if y.is_file() and (o := self._ozet(y))]
        ozetler.sort(key=lambda o: o["_mtime"], reverse=True)
        for o in ozetler:
            o.pop("_mtime")
        return ozetler[:azami]

    # --- arşiv (silme yok: taşıma) ---
    def arsivle(self, sohbet_id: str) -> list[Path]:
        """Sohbetin dosyalarını arsiv\\ altına ezmeden taşır. Taşınan yeni yolları döndürür."""
        kaynaklar = [p for p in (self._akis_yolu(sohbet_id), self._baglam_yolu(sohbet_id)) if p.is_file()]
        if not kaynaklar:
            raise FileNotFoundError("Sohbet bulunamadı.")
        self.arsiv_dizini.mkdir(parents=True, exist_ok=True)
        tasinan = []
        for k in kaynaklar:
            hedef = _bos_ad(self.arsiv_dizini / k.name)
            shutil.move(str(k), str(hedef))
            tasinan.append(hedef)
        return tasinan
