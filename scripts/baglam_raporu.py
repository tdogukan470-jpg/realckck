"""Bağlam (num_ctx) doluluk raporu: logs/islem_gecmisi.jsonl'deki model çağrısı ölçümlerini özetler.

Kullanım (D:\\Asistan içinde):  .venv\\Scripts\\python.exe scripts\\baglam_raporu.py config.yaml
Sadece log okur, hiçbir dosyayı değiştirmez. Gerçek Ollama ölçümleriyle PC'de henüz test EDİLMEDİ.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from asistan.baglam import baglam_raporu  # noqa: E402
from asistan.config import ayarlari_yukle  # noqa: E402
from asistan.islem_log import islemleri_oku  # noqa: E402

ETIKETLER = {
    "cagri_sayisi": "Ölçülen model çağrısı",
    "baglam_token": "Ayarlı bağlam (baglam_token)",
    "uyari_sayisi": "Bağlam uyarısı",
    "en_buyuk_token": "En büyük istem (token)",
    "ortanca_token": "Ortanca istem (token)",
    "en_buyuk_oran": "En büyük / bağlam",
    "karakter_per_token": "Karakter / token (ölçülen)",
}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ayarlar = ayarlari_yukle(sys.argv[1] if len(sys.argv) > 1 else "config.yaml")
    rapor = baglam_raporu(islemleri_oku(ayarlar), ayarlar.baglam_token)
    for anahtar, etiket in ETIKETLER.items():
        if anahtar in rapor:
            print(f"{etiket}: {rapor[anahtar]}")
    print()
    print("Öneri:", rapor["oneri"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
