"""Kullanım (D:\\Asistan içinde):  python -m asistan.web [config.yaml] [--tarayici-acma]

PC'de gerçek Ollama ile test EDİLMEDİ.
"""

import sys

from .sunucu import calistir

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows konsolunda Türkçe karakterler
    argumanlar = [a for a in sys.argv[1:] if not a.startswith("--")]
    calistir(argumanlar[0] if argumanlar else "config.yaml", tarayici_ac="--tarayici-acma" not in sys.argv)
