from .belge import belge_araclari
from .dosya import dosya_araclari
from .hafiza import hafiza_araclari
from .hesap import hesap_araclari
from .kayit import Arac, AracKaydi, ArgumanHatasi
from .notlar import not_araclari
from .ofis import ofis_araclari


def tum_araclar() -> list[Arac]:
    """Asistanın kullandığı bütün araçlar (dosya + belge özeti + not + Word/Excel + hesap + hafıza)."""
    return (dosya_araclari() + belge_araclari() + not_araclari() + ofis_araclari() + hesap_araclari()
            + hafiza_araclari())


__all__ = ["Arac", "belge_araclari", "AracKaydi", "ArgumanHatasi", "dosya_araclari", "hafiza_araclari", "hesap_araclari", "not_araclari", "ofis_araclari", "tum_araclar"]
