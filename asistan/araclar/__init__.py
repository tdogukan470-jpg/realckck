from .dosya import dosya_araclari
from .kayit import Arac, AracKaydi, ArgumanHatasi
from .notlar import not_araclari


def tum_araclar() -> list[Arac]:
    """Asistanın kullandığı bütün araçlar (dosya + not)."""
    return dosya_araclari() + not_araclari()


__all__ = ["Arac", "AracKaydi", "ArgumanHatasi", "dosya_araclari", "not_araclari", "tum_araclar"]
