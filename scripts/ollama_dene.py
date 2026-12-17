"""Kurulum günü PC'de çalıştırılacak duman testi: Ollama + araç döngüsü gerçek modelle çalışıyor mu?

Kullanım (D:\\Asistan içinde):  python scripts\\ollama_dene.py [config.yaml]
Bulutta çalıştırılamaz (model yok). PC'de henüz test EDİLMEDİ.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from asistan.ajan import Ajan  # noqa: E402
from asistan.araclar import Arac, AracKaydi  # noqa: E402
from asistan.config import ayarlari_yukle  # noqa: E402
from asistan.llm import OllamaHatasi, OllamaLLM  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows konsolunda Türkçe karakterler
    ayar_yolu = sys.argv[1] if len(sys.argv) > 1 else "config.yaml"
    ayarlar = ayarlari_yukle(ayar_yolu)
    llm = OllamaLLM(ayarlar.model, ayarlar.ollama_url, secenekler={"num_ctx": ayarlar.baglam_token})
    try:
        yuklu = llm.modeller()
    except OllamaHatasi as e:
        print("HATA:", e)
        return 1
    print("Yüklü modeller:", ", ".join(yuklu) or "(yok)")
    if ayarlar.model not in yuklu:
        print(f"UYARI: {ayarlar.model} yüklü değil. Çalıştırın: ollama pull {ayarlar.model}")
        return 1

    kayit = AracKaydi(
        [
            Arac(
                "carp",
                "İki sayıyı çarpar. Çarpma işlemleri için her zaman bunu kullan.",
                lambda a, x, y: x * y,
                {
                    "type": "object",
                    "properties": {"x": {"type": "number"}, "y": {"type": "number"}},
                    "required": ["x", "y"],
                },
            )
        ]
    )
    sonuc = Ajan(llm, kayit, ayarlar).calistir("1234,5 ile 87'yi çarpar mısın?")
    print("Cevap:", sonuc.cevap)
    print("Araç çağrıları:", [(c.ad, c.argumanlar, c.sonuc, c.hata) for c in sonuc.arac_cagrilari])
    dogru = any(c.basarili and abs(float(c.sonuc) - 107401.5) < 1e-6 for c in sonuc.arac_cagrilari)
    print("BAŞARILI: model aracı doğru çağırdı." if dogru else "BAŞARISIZ: model aracı doğru çağırmadı.")
    return 0 if dogru else 2


if __name__ == "__main__":
    raise SystemExit(main())
