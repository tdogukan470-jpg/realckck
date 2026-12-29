"""Arayüzde (onay kutusu, araç listesi) gösterilen Türkçe araç ve parametre adları.

Sadece GÖSTERİM içindir: modele giden araç tanımları değişmez (bağlam boyutu aynı kalır).
Kullanıcı onay verirken ham `silinecekten_geri_al` / `uzerine_yaz` yerine
"Silinenden geri alma" / "Var olanın üzerine yaz" görür. Değerler de okunur biçime çevrilir
(true -> "Evet", uzun metin kısaltılır), ama ham argümanlar API yanıtında ayrıca durur.

Yeni araç eklenince buraya da etiket eklenmeli; `tests/test_etiketler.py` eksikleri yakalar.
"""

from __future__ import annotations

import json
from typing import Any

ARAC_ETIKETLERI: dict[str, str] = {
    "dosya_listele": "Klasörü listeleme",
    "dosya_ara": "Dosya arama",
    "dosya_oku": "Dosya okuma",
    "dosya_tasi": "Dosya taşıma",
    "dosya_sil_istegi": "Silinecekler klasörüne taşıma",
    "silinecekten_geri_al": "Silinenden geri alma",
    "klasor_duzen_onerisi": "Klasör düzeni önerisi",
    "klasor_duzenle_uygula": "Klasör düzenini uygulama",
    "belge_ozetle": "Belge özetleme",
    "not_ekle": "Not ekleme",
    "notlari_ara": "Notlarda arama",
    "not_guncelle": "Not değiştirme",
    "not_arsivle": "Notu arşivleme",
    "gunluk_ozet": "Günlük özet",
    "haftalik_ozet": "Haftalık özet",
    "notlari_disa_aktar": "Notları dosyaya aktarma",
    "docx_olustur": "Word belgesi oluşturma",
    "docx_ozetle": "Word belgesini okuma",
    "xlsx_analiz": "Excel analizi",
    "xlsx_olustur": "Excel dosyası oluşturma",
    "hesapla": "Hesaplama",
    "birim_cevir": "Birim çevirme",
    "geometri": "Geometri hesabı",
    "yuzde_hesapla": "Yüzde hesabı",
    "tarih_hesapla": "Tarih hesabı",
    "koordinat_cevir": "Koordinat dönüşümü",
    "hafizaya_yaz": "Hafızaya yazma",
    "hafizadan_unut": "Hafızadan unutturma",
}

# Bütün araçlarda aynı anlamdaki parametreler.
_ORTAK: dict[str, str] = {
    "yol": "Dosya / klasör",
    "kaynak": "Nereden",
    "hedef": "Nereye",
    "neden": "Neden",
    "klasor": "Klasör",
    "ad": "Ad",
    "uzanti": "Uzantı",
    "icerik": "İçerik",
    "baslangic": "Başlangıç",
    "bitis": "Bitiş",
    "yontem": "Düzenleme yöntemi",
    "oneri_kimligi": "Öneri numarası",
    "odak": "Odak",
    "uzunluk": "Uzunluk",
    "metin": "Metin",
    "baslik": "Başlık",
    "etiketler": "Etiketler",
    "etiket": "Etiket",
    "tur": "Tür",
    "tarih": "Tarih",
    "sorgu": "Aranan",
    "arsiv_dahil": "Arşiv dahil",
    "id": "Not numarası",
    "ekle": "Sona ekle",
    "geri_al": "Arşivden geri al",
    "hedef_klasor": "Kaydedilecek klasör",
    "tablo": "Tablo",
    "uzerine_yaz": "Var olanın üzerine yaz",
    "sayfalar": "Sayfalar",
    "sayfa": "Sayfa",
    "baslik_satiri": "Başlık satırı",
    "grup_sutun": "Gruplanacak sütun",
    "deger_sutun": "Değer sütunu",
    "ifade": "İfade",
    "basamak": "Ondalık basamak",
    "deger": "Değer",
    "sekil": "Şekil",
    "kenar": "Kenar",
    "en": "En",
    "boy": "Boy",
    "yukseklik": "Yükseklik",
    "yaricap": "Yarıçap",
    "cap": "Çap",
    "a": "a",
    "b": "b",
    "c": "c",
    "birim": "Birim",
    "islem": "İşlem",
    "gun": "Gün",
    "numara": "Bilgi numarası",
    "girdi": "Girdi türü",
    "cikti": "Çıktı türü",
    "enlem": "Enlem",
    "boylam": "Boylam",
    "saga": "Sağa (Y, doğu)",
    "yukari": "Yukarı (X, kuzey)",
    "dilim": "Dilim / orta meridyen",
    "hedef_dilim": "Hedef dilim / orta meridyen",
}

# Aynı adın o araçta farklı anlamı varsa.
_ARACA_OZEL: dict[str, dict[str, str]] = {
    "dosya_listele": {"yol": "Klasör"},
    "klasor_duzen_onerisi": {"yol": "Klasör"},
    "klasor_duzenle_uygula": {"yol": "Klasör"},
    "dosya_sil_istegi": {"yol": "Taşınacak dosya / klasör"},
    "silinecekten_geri_al": {"yol": "Geri alınacak dosya"},
    "dosya_ara": {"ad": "Adında geçen", "icerik": "İçinde geçen"},
    "dosya_oku": {"baslangic": "Kaçıncı karakterden"},
    "belge_ozetle": {"baslangic": "Kaçıncı karakterden"},
    "docx_olustur": {"yol": "Kaydedilecek dosya", "baslik": "Belge başlığı"},
    "xlsx_olustur": {"yol": "Kaydedilecek dosya"},
    "xlsx_analiz": {"yol": "Excel dosyası"},
    "docx_ozetle": {"yol": "Word dosyası"},
    "hafizaya_yaz": {"metin": "Hatırlanacak bilgi"},
    "birim_cevir": {"kaynak": "Hangi birimden", "hedef": "Hangi birime"},
}

_SECENEKLER: dict[str, dict[Any, str]] = {
    "yontem": {"tur": "Dosya türüne göre", "tarih": "Tarihe göre (yıl/ay)", "uzanti": "Uzantıya göre"},
    "uzunluk": {"kisa": "Kısa", "orta": "Orta", "uzun": "Uzun"},
    "tur": {"not": "Not", "gunluk": "Günlük"},
    "girdi": {"cografi": "Coğrafi (enlem/boylam)", "utm": "UTM (6°)", "tm3": "TM 3°"},
    "cikti": {"cografi": "Coğrafi (enlem/boylam)", "utm": "UTM (6°)", "tm3": "TM 3°"},
}

AZAMI_GOSTERIM = 600  # tek bir değerin kutuda gösterilecek en fazla karakteri


def arac_etiketi(ad: str) -> str:
    """Türkçe ad; bilinmeyen araçta ham ad (gizlenmez)."""
    return ARAC_ETIKETLERI.get(ad, ad)


def parametre_etiketi(arac: str, param: str) -> str:
    return _ARACA_OZEL.get(arac, {}).get(param) or _ORTAK.get(param, param)


def deger_gosterimi(param: str, deger: Any) -> str:
    """Değeri insanın okuyacağı tek satır/paragraf metne çevirir. Uzunsa kısaltır ve bunu söyler."""
    if isinstance(deger, bool):
        return "Evet" if deger else "Hayır"
    if deger is None:
        return "—"
    secenek = _SECENEKLER.get(param, {})
    if isinstance(deger, str) and deger in secenek:
        return secenek[deger]
    if isinstance(deger, (int, float)):
        return str(deger)
    if isinstance(deger, str):
        metin = deger
    elif isinstance(deger, list) and param == "tablo":
        metin = f"{len(deger)} satır"
        return metin
    elif isinstance(deger, list) and param == "sayfalar":
        adlar = [str(s.get("ad") or f"Sayfa{i}") if isinstance(s, dict) else "?" for i, s in enumerate(deger, 1)]
        return f"{len(deger)} sayfa: " + ", ".join(adlar)
    else:
        metin = json.dumps(deger, ensure_ascii=False)
    if len(metin) > AZAMI_GOSTERIM:
        return metin[:AZAMI_GOSTERIM] + f"… (toplam {len(metin)} karakter)"
    return metin


def argumanlari_etiketle(arac: str, argumanlar: dict) -> list[list[str]]:
    """[[Türkçe parametre adı, gösterilecek değer], ...] — onay kutusundaki tablo satırları."""
    return [[parametre_etiketi(arac, k), deger_gosterimi(k, v)] for k, v in argumanlar.items()]
