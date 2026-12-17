"""Sohbet geçmişini modelin bağlamına sığdırma.

Sorun: Her ajan çağrısında modele sistem mesajı + araç tanımları (~8.800 karakter) + bütün geçmiş
gider. Eskiden geçmiş sabit "son 40 mesaj" ile kırpılıyordu; 40 mesajın içinde birkaç dosya okuma
sonucu (her biri 6.000 karaktere kadar) varsa 8192 token bağlam dolar ve Ollama istemin BAŞINI
sessizce keser (sistem mesajı kaybolur).

Burada geçmiş bir KARAKTER bütçesine sığdırılır (token sayısı bulutta ölçülemiyor; karakter bütçesi
kaba bir vekildir, PC'de `llm_cagrisi` logundaki `prompt_eval_count` ile ayarlanacak):

1. Bütçeye sığıyorsa dokunulmaz.
2. Eski turlardaki (son tur hariç) araç sonuçları kısaltılır (geçerli JSON kalır; not id'leri, dosya
   adları gibi kısa alanlar korunur, uzun metin/listeler kısalır).
3. Hâlâ sığmıyorsa eski turlardaki araç çağrıları ve sonuçları tamamen çıkarılır; kullanıcı ve
   asistan METNİ korunur ("dosyayı okudum, toplam 4.630,75" gibi cevaplar kalır).
4. Hâlâ sığmıyorsa en eski turlar atılır. Son tur her zaman kalır.

Bir "tur" bir kullanıcı mesajıyla başlar. Kesim her zaman tur sınırında yapılır: araç çağrısı olup
sonucu olmayan (ya da sonucu olup çağrısı olmayan) yarım bir parça modele gitmez.
Girdi listesi ve içindeki sözlükler DEĞİŞTİRİLMEZ (onay bekleyen ajan durumu aynı nesneleri tutar).
"""

from __future__ import annotations

import json

from .ajan import sonucu_sigdir
from .llm.olcum import mesaj_karakteri

AZAMI_GECMIS_MESAJ = 40
# 8192 token bağlam için geçmiş bütçesi (karakter). TAHMİN (PC'de ölçülmedi), ~3 karakter/token varsayımıyla:
#   sistem + araç tanımları ~9.500 karakter ≈ 2.800 token, geçmiş 6.000 ≈ 2.000, bu turun araç sonucu
#   (≤ 6.000 karakter) ≈ 2.000, cevap payı ~500 token -> toplam ≈ 7.300 / 8192.
GECMIS_KARAKTER_8K = 6000
ESKI_ARAC_SONUCU_SINIRI = 400


def gecmis_butcesi(baglam_token: int) -> int:
    """num_ctx'e orantılı geçmiş bütçesi (karakter)."""
    return max(2000, GECMIS_KARAKTER_8K * baglam_token // 8192)


def _turlara_bol(mesajlar: list[dict]) -> list[list[dict]]:
    turlar: list[list[dict]] = []
    for m in mesajlar:
        if m.get("role") == "system":
            continue
        if m.get("role") == "user":
            turlar.append([m])
        elif turlar:  # ilk kullanıcı mesajından önceki artıklar atılır
            turlar[-1].append(m)
    return turlar


def _duz(turlar: list[list[dict]]) -> list[dict]:
    return [m for t in turlar for m in t]


def _arac_sonucunu_kisalt(m: dict, sinir: int) -> dict:
    icerik = m.get("content") or ""
    if len(icerik) <= sinir:
        return m
    try:
        govde = json.loads(icerik)
    except (json.JSONDecodeError, TypeError):
        govde = None
    if isinstance(govde, dict):
        yeni = sonucu_sigdir(govde, sinir)
    else:
        yeni = icerik[:sinir] + " ...[eski sonuç kısaltıldı]"
    return {**m, "content": yeni}


def _arac_mesaji_mi(m: dict) -> bool:
    return m.get("role") == "tool" or (m.get("role") == "assistant" and bool(m.get("tool_calls")))


def gecmisi_sigdir(
    mesajlar: list[dict],
    butce: int = GECMIS_KARAKTER_8K,
    azami_mesaj: int = AZAMI_GECMIS_MESAJ,
    eski_sonuc_siniri: int = ESKI_ARAC_SONUCU_SINIRI,
) -> list[dict]:
    """Geçmişi (sistem mesajı hariç) `butce` karaktere ve `azami_mesaj` mesaja sığdırır."""
    turlar = _turlara_bol(mesajlar)
    if not turlar:
        return []

    def sigar(t: list[list[dict]]) -> bool:
        duz = _duz(t)
        return len(duz) <= azami_mesaj and mesaj_karakteri(duz) <= butce

    if sigar(turlar):
        return _duz(turlar)

    # 2) Eski turlardaki araç sonuçlarını kısalt.
    turlar = [[_arac_sonucunu_kisalt(m, eski_sonuc_siniri) if m.get("role") == "tool" else m for m in t]
              for t in turlar[:-1]] + [turlar[-1]]
    if sigar(turlar):
        return _duz(turlar)

    # 3) Eski turlardan araç çağrılarını/sonuçlarını çıkar, metni koru (en eskiden başlayarak).
    for i in range(len(turlar) - 1):
        temiz = [m for m in turlar[i] if not _arac_mesaji_mi(m)]
        if len(temiz) < len(turlar[i]):
            # Araçla yapılan iş tamamen kaybolmasın: asistanın son cevabı zaten metinde.
            turlar[i] = temiz
            if sigar(turlar):
                return _duz(turlar)

    # 4) En eski turları at; son tur her zaman kalır.
    while len(turlar) > 1 and not sigar(turlar):
        turlar.pop(0)
    return _duz(turlar)


def baglam_raporu(kayitlar: list[dict], baglam_token: int) -> dict:
    """İşlem logundaki `llm_cagrisi` kayıtlarından bağlam doluluğu raporu (PC'de num_ctx kararı için).

    Ollama'nın verdiği `prompt_eval_count` (gerçek token) ile bizim saydığımız karakteri karşılaştırır:
    ölçülen karakter/token oranı geçmiş bütçesini (GECMIS_KARAKTER_8K, şimdilik tahmin) ayarlamaya yarar.
    Not: Ollama istem önbelleğini kullandığında prompt_eval_count küçük görünebilir (doğrulanmadı);
    bu yüzden karar EN BÜYÜK değere göre verilir.
    """
    olcumler = [k for k in kayitlar if k.get("islem") == "llm_cagrisi"
                and isinstance(k.get("prompt_eval_count"), int) and k["prompt_eval_count"] > 0]
    uyari = sum(1 for k in kayitlar if k.get("islem") == "llm_cagrisi" and k.get("baglam_uyarisi"))
    rapor: dict = {"cagri_sayisi": len(olcumler), "baglam_token": baglam_token, "uyari_sayisi": uyari}
    if not olcumler:
        rapor["oneri"] = ("Henüz ölçüm yok. Asistanı birkaç gün normal kullanın (uzun belge, dosya okuma, "
                          "uzun sohbet), sonra bu raporu tekrar çalıştırın.")
        return rapor
    tokenler = sorted(k["prompt_eval_count"] for k in olcumler)
    karakter = sum(int(k.get("mesaj_karakter", 0)) + int(k.get("arac_tanimi_karakter", 0)) for k in olcumler)
    en_buyuk = tokenler[-1]
    rapor.update({
        "en_buyuk_token": en_buyuk,
        "ortanca_token": tokenler[len(tokenler) // 2],
        "en_buyuk_oran": round(en_buyuk / baglam_token, 2),
        "karakter_per_token": round(karakter / sum(tokenler), 2),
    })
    if uyari or en_buyuk >= 0.9 * baglam_token:
        rapor["oneri"] = (f"Bağlam doluyor ({uyari} uyarı, en büyük istem {en_buyuk}/{baglam_token} token). "
                          "Ekran kartı belleği yetiyorsa config.yaml'da baglam_token: 12288 deneyin; sonra "
                          "'ollama ps' ile modelin hâlâ %100 GPU'da olduğunu kontrol edin. GPU oranı düşerse "
                          "8192'ye geri dönün.")
    elif en_buyuk < 0.6 * baglam_token:
        rapor["oneri"] = f"Bağlam yetiyor (en büyük istem {en_buyuk}/{baglam_token} token). Değiştirmeyin."
    else:
        rapor["oneri"] = (f"Sınırda ama taşmıyor (en büyük istem {en_buyuk}/{baglam_token} token). "
                          "Şimdilik değiştirmeyin; uyarı görürseniz 12288 deneyin.")
    return rapor
