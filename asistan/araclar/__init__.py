from .dosya import dosya_araclari
from .hesap import hesap_araclari
from .kayit import Arac, AracKaydi, ArgumanHatasi
from .notlar import not_araclari
from .ofis import ofis_araclari


def tum_araclar() -> list[Arac]:
    """Asistanın kullandığı bütün araçlar (dosya + not + Word/Excel + hesap)."""
    return dosya_araclari() + not_araclari() + ofis_araclari() + hesap_araclari()


__all__ = ["Arac", "AracKaydi", "ArgumanHatasi", "dosya_araclari", "hesap_araclari", "not_araclari", "ofis_araclari", "tum_araclar"]
