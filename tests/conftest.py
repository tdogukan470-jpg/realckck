import pytest

from asistan.config import ayarlari_dogrula


@pytest.fixture
def ortam(tmp_path):
    """Geçici bir 'D:' benzeri ortam: kok (Asistan) + izinli klasör + dışarıdaki klasör."""
    disk = tmp_path / "D"
    kok = disk / "Asistan"
    belgeler = disk / "Belgeler"
    disari = tmp_path / "Disari"
    for d in (kok, belgeler, disari):
        d.mkdir(parents=True)
    ayarlar = ayarlari_dogrula(
        {"kok_dizin": str(kok), "izinli_klasorler": [str(disk)]}
    )
    return {"ayarlar": ayarlar, "disk": disk, "kok": kok, "belgeler": belgeler, "disari": disari}
