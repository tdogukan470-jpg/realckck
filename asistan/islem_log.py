"""Her işlemin kaydı: logs/islem_gecmisi.jsonl (satır başına bir JSON, UTF-8)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import Ayarlar


def _simdi() -> datetime:
    """Testlerde monkeypatch ile değiştirilir."""
    return datetime.now()


def islem_kaydet(ayarlar: Ayarlar, islem: str, basarili: bool = True, **detay: Any) -> dict:
    kayit = {
        "zaman": _simdi().isoformat(timespec="seconds"),
        "islem": islem,
        "basarili": basarili,
        **{k: (str(v) if isinstance(v, Path) else v) for k, v in detay.items()},
    }
    dosya = ayarlar.islem_log_dosyasi
    dosya.parent.mkdir(parents=True, exist_ok=True)
    with open(dosya, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(kayit, ensure_ascii=False, default=str) + "\n")
    return kayit


def islemleri_oku(ayarlar: Ayarlar) -> list[dict]:
    dosya = ayarlar.islem_log_dosyasi
    if not dosya.is_file():
        return []
    with open(dosya, encoding="utf-8") as f:
        return [json.loads(satir) for satir in f if satir.strip()]
