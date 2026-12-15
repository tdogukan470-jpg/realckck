"""Testler için küçük PDF üretici (dış kütüphane yok, sadece ASCII metin).

reportlab gibi bir bağımlılık eklememek için elle yazılmış en basit PDF: her sayfa için
Helvetica ile satır satır metin. pypdf bu metni çıkarabilir.
"""

from __future__ import annotations

from pathlib import Path


def _kacis(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf_yaz(yol: Path, sayfalar: list[list[str]]) -> Path:
    """sayfalar: her sayfa bir satır listesi. Satırlar ASCII olmalı."""
    nesneler: list[bytes] = []

    def ekle(govde: bytes) -> int:
        nesneler.append(govde)
        return len(nesneler)

    katalog = ekle(b"")  # 1: sonra doldurulur
    sayfalar_no = ekle(b"")  # 2
    font = ekle(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    sayfa_nolari = []
    for satirlar in sayfalar:
        akis = "BT /F1 9 Tf 11 TL 40 800 Td " + " ".join(f"({_kacis(s)}) Tj T*" for s in satirlar) + " ET"
        akis_b = akis.encode("ascii")
        icerik = ekle(b"<< /Length %d >>\nstream\n" % len(akis_b) + akis_b + b"\nendstream")
        sayfa_nolari.append(ekle(
            f"<< /Type /Page /Parent {sayfalar_no} 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 {font} 0 R >> >> /Contents {icerik} 0 R >>".encode("ascii")
        ))
    nesneler[katalog - 1] = f"<< /Type /Catalog /Pages {sayfalar_no} 0 R >>".encode("ascii")
    kids = " ".join(f"{n} 0 R" for n in sayfa_nolari)
    nesneler[sayfalar_no - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(sayfa_nolari)} >>".encode("ascii")

    cikti = bytearray(b"%PDF-1.4\n")
    konumlar = []
    for i, govde in enumerate(nesneler, 1):
        konumlar.append(len(cikti))
        cikti += f"{i} 0 obj\n".encode("ascii") + govde + b"\nendobj\n"
    xref = len(cikti)
    cikti += f"xref\n0 {len(nesneler) + 1}\n0000000000 65535 f \n".encode("ascii")
    for k in konumlar:
        cikti += f"{k:010d} 00000 n \n".encode("ascii")
    cikti += f"trailer\n<< /Size {len(nesneler) + 1} /Root {katalog} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
    yol.write_bytes(bytes(cikti))
    return yol
