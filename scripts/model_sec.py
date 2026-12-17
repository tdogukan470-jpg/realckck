"""Kurulum günü: aday modelleri bu bilgisayarda Türkçe görev setinde ölçer ve en iyisini önerir.

Kullanım (D:\\Asistan içinde):
  model_sec.bat
  ya da:  .venv\\Scripts\\python.exe scripts\\model_sec.py config.yaml [--modeller a,b] [--uygula | --sorma]

- Ölçülecek modeller önce indirilmiş olmalı:  ollama pull qwen3:8b  (eksikler ekrana yazılır, atlanır).
- Görevler geçici bir klasörde çalışır; dosyalarınıza ve notlarınıza dokunulmaz.
- Rapor: D:\\Asistan\\logs\\model_sec_<tarih>.md (+ .json).
- config.yaml'daki model ancak siz "e" derseniz (ya da --uygula verirseniz) değişir; önce yedek alınır.

Bulutta sahte LLM ile test edildi; gerçek modellerle PC'de TEST EDİLMEDİ.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from asistan.config import AyarHatasi, ayarlari_yukle  # noqa: E402
from asistan.model_sec import (  # noqa: E402
    ADAY_MODELLER,
    config_model_guncelle,
    en_iyi,
    kullanilabilir_modeller,
    model_olc,
    ozet_tablo,
    rapor_yaz,
)


def _ollama_fabrikasi(ayarlar):
    from asistan.llm import OllamaLLM

    return lambda model: OllamaLLM(model, ayarlar.ollama_url, secenekler={"num_ctx": ayarlar.baglam_token})


def main(argv: list[str] | None = None, llm_fabrikasi: Callable | None = None,
         girdi: Callable[[str], str] = input, etkilesimli: bool | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows konsolunda Türkçe karakterler
    p = argparse.ArgumentParser(description="Yerel modelleri ölçüp en iyisini önerir.")
    p.add_argument("config", nargs="?", default="config.yaml")
    p.add_argument("--modeller", default=",".join(ADAY_MODELLER), help="virgülle ayrılmış model adları")
    p.add_argument("--uygula", action="store_true", help="sormadan config.yaml'a yaz (yedek alınır)")
    p.add_argument("--sorma", action="store_true", help="config.yaml'a hiç dokunma, sadece rapor")
    a = p.parse_args(argv)

    try:
        ayarlar = ayarlari_yukle(a.config)
    except AyarHatasi as e:
        print("HATA:", e)
        return 1
    fabrika = (llm_fabrikasi or _ollama_fabrikasi(ayarlar))
    adaylar = [m.strip() for m in a.modeller.split(",") if m.strip()]

    try:
        yuklu = fabrika(ayarlar.model).modeller()
    except Exception as e:  # noqa: BLE001
        print(f"HATA: Ollama'ya bağlanılamadı ({ayarlar.ollama_url}). Ollama açık mı? ({e})")
        return 1
    var, yok = kullanilabilir_modeller(adaylar, yuklu)
    for m in yok:
        print(f"ATLANDI: {m} indirilmemiş. Ölçmek isterseniz önce:  ollama pull {m}")
    if not var:
        print("Ölçülecek model yok. En az bir modeli indirip tekrar deneyin.")
        return 1

    print(f"Ölçülecek modeller: {', '.join(var)}  (her model için birkaç dakika sürebilir)")
    sonuclar = [model_olc(m, fabrika(m), ilerleme=print) for m in var]
    secilen = en_iyi(sonuclar)
    md, _ = rapor_yaz(ayarlar, sonuclar, secilen)

    print("\nSONUÇ")
    for model, puan, ek in ozet_tablo(sonuclar):
        print(f"  {model:<28} puan {puan:>5}   {ek}")
    print(f"Rapor: {md}")
    if secilen is None:
        print("Hiçbir model ölçülemedi; config.yaml değişmedi.")
        return 1
    print(f"Öneri: {secilen.model}")
    if secilen.model == ayarlar.model:
        print("config.yaml zaten bu modeli kullanıyor; değişiklik gerekmiyor.")
        return 0
    if a.sorma:
        print(f"config.yaml değiştirilmedi (--sorma). Elle değiştirmek için 'model:' satırını '{secilen.model}' yapın.")
        return 0
    if not a.uygula:
        if etkilesimli is None:
            etkilesimli = sys.stdin is not None and sys.stdin.isatty()
        if not etkilesimli:
            print("config.yaml değiştirilmedi (onay alınamadı). Uygulamak için --uygula ile çalıştırın.")
            return 0
        cevap = girdi(f"config.yaml'daki model '{ayarlar.model}' yerine '{secilen.model}' yapılsın mı? (e/h): ")
        if cevap.strip().lower() not in ("e", "evet", "y", "yes"):
            print("config.yaml değiştirilmedi.")
            return 0
    yedek = config_model_guncelle(Path(a.config), ayarlar, secilen.model)
    print(f"config.yaml güncellendi: model = {secilen.model}" + (f"  (yedek: {yedek})" if yedek else ""))
    print("Asistan açıksa kapatıp baslat.bat ile yeniden açın.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
