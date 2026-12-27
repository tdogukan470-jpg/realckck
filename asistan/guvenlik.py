r"""Yol denetimi ve yedekleme. Tüm dosya araçları buradan geçmek ZORUNDA.

Kurallar (değiştirilemez):
- Araçlar sadece config'teki izinli klasörlerin içinde çalışır.
- Yasaklı klasörler (en az: kok_dizin = D:\Asistan) izinli klasörün içinde olsa bile kapalıdır.
- Göreli yol, '..' ile dışarı kaçma ve kısayol (symlink/junction) ile dışarı kaçma engellenir.
- Üzerine yazmadan önce yedek alınır (yedekle()).
- Windows'a özgü tehlikeli adlar her platformda reddedilir (windows_ad_denetimi()):
  NTFS gizli akışı (`rapor.txt:gizli`), aygıt adları (`NUL`, `CON.txt`: NUL'a taşınan
  dosya yok olur = silme), \\?\ ve \\.\ ile başlayan aygıt yolları, sonu nokta/boşlukla biten
  parçalar (Windows sessizce kırpar, başka dosyayı gösterir) ve yasak karakterler.
"""

from __future__ import annotations

import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from .config import Ayarlar


class IzinHatasi(PermissionError):
    """İstenen yol izinli klasörlerin dışında ya da yasaklı."""


def icinde_mi(yol: str, kok: str, yolmodul=os.path) -> bool:
    """`yol`, `kok` klasörünün kendisi ya da altında mı?

    `yolmodul` testlerde Windows kuralları için `ntpath` verilebilir
    (büyük/küçük harf duyarsız, ters bölü). Yollar önceden çözümlenmiş olmalı.
    """
    y = yolmodul.normcase(yolmodul.normpath(yol))
    k = yolmodul.normcase(yolmodul.normpath(kok))
    try:
        return yolmodul.commonpath([y, k]) == k
    except ValueError:  # farklı sürücüler (C: vs D:) ya da karışık yol türleri
        return False


# Windows aygıt adları: uzantılı hâlleri de (NUL.txt, "con .docx") aygıta gider.
WINDOWS_AYGIT_ADLARI = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"COM{i}" for i in "0123456789¹²³"}
    | {f"LPT{i}" for i in "0123456789¹²³"}
)
_YASAK_KARAKTER = re.compile(r'[<>"|?*\x00-\x1f]')


def aygit_adi_mi(parca: str) -> bool:
    """Yol parçası Windows'ta bir aygıta (NUL, CON, COM1 ...) mı gider?"""
    kok = parca.split(".")[0].rstrip(" ").upper()
    return kok in WINDOWS_AYGIT_ADLARI


def windows_ad_denetimi(ham: str) -> None:
    """Windows'ta tehlikeli/yanıltıcı yolu reddeder (IzinHatasi). Platformdan bağımsız metin denetimi."""
    if ham.startswith(("\\\\?\\", "\\\\.\\", "//?/", "//./")):
        raise IzinHatasi(f"Aygıt yolu (\\\\?\\ ya da \\\\.\\) kullanılamaz: {ham}")
    govde = ham
    if len(govde) >= 2 and govde[1] == ":" and govde[0].isalpha():
        govde = govde[2:]  # sürücü harfindeki iki nokta serbest
    if ":" in govde:
        raise IzinHatasi(
            f"Yolda ':' olamaz (Windows'ta gizli veri akışı oluşturur): {ham}"
        )
    if _YASAK_KARAKTER.search(govde):
        raise IzinHatasi(f'Yolda Windows\'un kabul etmediği karakter var (< > " | ? * ya da kontrol karakteri): {ham}')
    for parca in re.split(r"[\\/]+", govde):
        if parca in ("", ".", ".."):
            continue
        if parca != parca.rstrip(" ."):
            raise IzinHatasi(
                f"Dosya/klasör adı nokta ya da boşlukla bitemez (Windows bunu kırpar): '{parca}'"
            )
        if aygit_adi_mi(parca):
            raise IzinHatasi(
                f"'{parca}' Windows'ta ayrılmış bir aygıt adı (NUL, CON, COM1 ...); dosya adı olarak kullanılamaz."
            )


def _coz(yol: str | Path) -> Path:
    # strict=False: henüz var olmayan hedef dosyalar için de çalışır.
    # resolve() kısayolları ve '..' parçalarını çözer, böylece dışarı kaçış görünür olur.
    return Path(os.path.abspath(Path(yol).expanduser())).resolve(strict=False)


def guvenli_yol(yol: str | Path, ayarlar: Ayarlar) -> Path:
    """Yolu çözümler; izinli değilse IzinHatasi fırlatır. Dönen yol mutlaktır."""
    ham = str(yol).strip()
    if not ham:
        raise IzinHatasi("Boş yol verildi.")
    if not Path(ham).is_absolute() and not os.path.isabs(ham):
        raise IzinHatasi(f"Tam yol gerekli (örnek: D:\\Belgeler\\rapor.docx), verilen: {ham}")
    windows_ad_denetimi(ham)

    cozulmus = _coz(ham)
    s = str(cozulmus)

    for yasak in ayarlar.yasakli_klasorler:
        if icinde_mi(s, str(_coz(yasak))):
            raise IzinHatasi(f"Bu klasör asistanın kendi klasörü/yasaklı: {cozulmus}")

    for izinli in ayarlar.izinli_klasorler:
        if icinde_mi(s, str(_coz(izinli))):
            return cozulmus

    izinliler = ", ".join(str(p) for p in ayarlar.izinli_klasorler)
    raise IzinHatasi(f"İzinli klasörlerin dışında: {cozulmus}. İzinli: {izinliler}")


def yedekle(dosya: str | Path, ayarlar: Ayarlar, simdi: datetime | None = None) -> Path | None:
    """Var olan dosyanın kopyasını yedek_dizini/YYYY-MM-DD/ altına alır.

    Dosya yoksa (üzerine yazılacak bir şey yoksa) None döner.
    Aynı saniyede aynı ada birden fazla yedek gelirse sona _1, _2 eklenir; yedekler asla ezilmez.
    """
    dosya = Path(dosya)
    if not dosya.is_file():
        return None
    simdi = simdi or datetime.now()
    hedef_dizin = ayarlar.yedek_dizini / simdi.strftime("%Y-%m-%d")
    hedef_dizin.mkdir(parents=True, exist_ok=True)
    temel = f"{simdi.strftime('%H%M%S')}_{dosya.stem}"
    hedef = hedef_dizin / f"{temel}{dosya.suffix}"
    sayac = 1
    while hedef.exists():
        hedef = hedef_dizin / f"{temel}_{sayac}{dosya.suffix}"
        sayac += 1
    shutil.copy2(dosya, hedef)
    return hedef
