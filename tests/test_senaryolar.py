"""Uçtan uca senaryo testleri: web API (FastAPI TestClient) + gerçek araçlar + sahte (mock) LLM.

Amaç: araçlar arası zincirlerde (oku -> hesapla -> yaz) kırık var mı bulmak. Sahte model sabit
yanıt vermez; bir önceki aracın modele giden MESAJ METNİNİ okuyup bir sonraki çağrıyı ondan üretir
(gerçek bir modelin göreceği şeyle aynı). Böylece modele giden içerik kesilirse / yanlış biçimdeyse
zincir burada kırılır.

Gerçek modelle (Ollama, 7-8B) PC'de test EDİLMEDİ: gerçek model aynı adımları seçmeyebilir.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from asistan.islem_log import islemleri_oku
from asistan.llm import AracCagrisi, MockLLM
from asistan.web import uygulama_olustur
from pdf_yardimci import pdf_yaz

HOST = "127.0.0.1:8765"


# ---------------------------------------------------------------- yardımcılar


@pytest.fixture
def web(ortam):
    def _kur(senaryo):
        llm = MockLLM(senaryo)
        app = uygulama_olustur(ortam["ayarlar"], llm)
        c = TestClient(app, base_url=f"http://{HOST}")
        c.headers["X-Asistan-Anahtar"] = app.state.sunucu.anahtar
        return c, llm

    return _kur


def arac_mesajlari(mesajlar: list[dict], n: int | None = None) -> list[str]:
    """Modele giden son araç mesajlarının HAM metni (son kullanıcı mesajından sonrakiler)."""
    son_kullanici = max(i for i, m in enumerate(mesajlar) if m["role"] == "user")
    tool = [m["content"] for m in mesajlar[son_kullanici:] if m["role"] == "tool"]
    return tool if n is None else tool[-n:]


def son_sonuc(mesajlar: list[dict]) -> dict:
    """Son araç mesajını JSON olarak çöz. Model metni kesilmiş görürse bu da başarısız olur."""
    govde = json.loads(arac_mesajlari(mesajlar)[-1])
    assert govde["basarili"], govde
    return govde["sonuc"]


def kesilme_yok(llm: MockLLM) -> None:
    """Hiçbir araç sonucu modele kesilmiş gitmemeli (kesilirse model veriyi sessizce kaybeder)."""
    for cagri in llm.cagrilar:
        for m in cagri["mesajlar"]:
            if m["role"] == "tool":
                assert "[kısaltıldı" not in m["content"], m["content"][-200:]
                json.loads(m["content"])  # geçerli JSON


def onayla(c, r, evet=True):
    assert r["durum"] == "onay_bekliyor", r
    return c.post("/api/onay", json={"sohbet_id": r["sohbet_id"], "onay_id": r["onay"]["onay_id"], "onay": evet}).json()


def tr_sayi(metin: str) -> float:
    """'1.250,50' -> 1250.5 (modelin yapacağı dönüşüm)."""
    return float(metin.replace(".", "").replace(",", "."))


# ---------------------------------------------------------------- 1) faturalar -> Excel


@pytest.fixture
def faturalar(ortam):
    k = ortam["belgeler"] / "Faturalar"
    k.mkdir()
    pdf_yaz(k / "fatura_ocak.pdf", [["ELEKTRIK FATURASI", "Donem: Ocak 2026", "Toplam: 1.250,50 TL"]])
    import docx

    d = docx.Document()
    d.add_paragraph("SU FATURASI")
    d.add_paragraph("Toplam: 980,25 TL")
    d.save(str(k / "fatura_subat.docx"))
    (k / "fatura_mart.txt").write_text("İnternet faturası — Mart\nToplam: 2.400,00 TL\n", encoding="utf-8")
    (k / "not_fatura_degil.txt").write_text("Bu bir alışveriş listesi.", encoding="utf-8")
    return k


def test_senaryo_faturalari_excele_dok(web, ortam, faturalar):
    hedef = ortam["belgeler"] / "fatura_ozeti.xlsx"
    durum: dict = {}

    def adim_oku(mesajlar, araclar):
        bulunan = son_sonuc(mesajlar)["sonuclar"]
        yollar = sorted(s["yol"] for s in bulunan if s["ad"].startswith("fatura_"))
        durum["yollar"] = yollar
        return [AracCagrisi("dosya_oku", {"yol": y}) for y in yollar]

    def adim_topla(mesajlar, araclar):
        metinler = arac_mesajlari(mesajlar, len(durum["yollar"]))
        tutarlar = []
        for ham in metinler:
            m = re.search(r"Toplam: ([\d.,]+) TL", ham)
            assert m, f"Model faturada tutarı göremedi: {ham[:300]}"
            tutarlar.append(m.group(1))
        durum["tutarlar"] = tutarlar
        return AracCagrisi("hesapla", {"ifade": " + ".join(tutarlar)})

    def adim_yaz(mesajlar, araclar):
        durum["toplam"] = son_sonuc(mesajlar)["sayi"]
        satirlar = [[Path(y).name, tr_sayi(t)] for y, t in zip(durum["yollar"], durum["tutarlar"])]
        return AracCagrisi("xlsx_olustur", {
            "yol": str(hedef),
            "sayfalar": [{"ad": "Faturalar", "basliklar": ["Dosya", "Tutar (TL)"],
                          "satirlar": satirlar, "toplam_satiri": True}],
        })

    def adim_dogrula(mesajlar, araclar):
        s = son_sonuc(mesajlar)
        assert s["hesaplanan_toplamlar"]["Faturalar"]["Tutar (TL)"] == durum["toplam"]
        return AracCagrisi("xlsx_analiz", {"yol": str(hedef)})

    def adim_cevap(mesajlar, araclar):
        tutar_sutunu = son_sonuc(mesajlar)["sutunlar"][1]
        durum["analiz"] = tutar_sutunu
        return f"3 faturayı {hedef.name} dosyasına yazdım. Toplam: {durum['toplam']} TL."

    c, llm = web([
        AracCagrisi("dosya_ara", {"klasor": str(ortam["belgeler"]), "ad": "fatura"}),
        adim_oku, adim_topla, adim_yaz, adim_dogrula, adim_cevap,
    ])
    r = c.post("/api/sohbet", json={"mesaj": "Belgeler'deki faturaları Excel'e dök"}).json()
    # Okuma ve hesap onaysız; yazma onay ister ve onaydan önce dosya YOK.
    assert r["onay"]["arac"] == "xlsx_olustur" and not hedef.exists()
    assert [a["ad"] for a in r["araclar"]] == ["dosya_ara", "dosya_oku", "dosya_oku", "dosya_oku", "hesapla"]
    assert all(a["basarili"] for a in r["araclar"])

    r2 = onayla(c, r)
    assert r2["durum"] == "tamam", r2
    assert r2["cevap"].endswith("Toplam: 4630.75 TL.")
    assert durum["tutarlar"] == ["2.400,00", "1.250,50", "980,25"]  # mart(txt), ocak(pdf), subat(docx)

    ws = openpyxl.load_workbook(hedef)["Faturalar"]
    satirlar = [tuple(h.value for h in r) for r in ws.iter_rows()]
    assert satirlar[0] == ("Dosya", "Tutar (TL)")
    assert satirlar[1:4] == [("fatura_mart.txt", 2400.0), ("fatura_ocak.pdf", 1250.5), ("fatura_subat.docx", 980.25)]
    assert satirlar[4] == ("TOPLAM", "=SUM(B2:B4)")
    # Analiz TOPLAM satırını veri sanmamalı: 3 fatura, toplam 4630.75.
    assert durum["analiz"]["sayi_adedi"] == 3 and durum["analiz"]["toplam"] == 4630.75
    kesilme_yok(llm)
    log = [k["islem"] for k in islemleri_oku(ortam["ayarlar"])]
    assert "arac:xlsx_olustur" in log and "web:onay" in log


# ---------------------------------------------------------------- 2) bugünkü notlar


def test_senaryo_not_al_ve_bugunu_ozetle(web, ortam):
    def adim_ozet(mesajlar, araclar):
        s = son_sonuc(mesajlar)
        assert s["tarih"] == date.today().isoformat()
        maddeler = "\n".join(f"- {n['metin']}" for n in s["notlar"])
        return f"Bugün {s['not_sayisi']} notun var:\n{maddeler}"

    def adim_disa_aktar(mesajlar, araclar):
        return AracCagrisi("notlari_disa_aktar", {"hedef_klasor": str(ortam["belgeler"])})

    def adim_son(mesajlar, araclar):
        return f"Dışa aktardım: {son_sonuc(mesajlar)['dosya']}"

    c, llm = web([
        [AracCagrisi("not_ekle", {"metin": "Yarın 10:00 diş hekimi", "etiketler": "sağlık"}),
         AracCagrisi("not_ekle", {"metin": "Doğalgaz faturasını öde (ılık su şikâyeti)", "etiketler": "ev"})],
        "İki not aldım.",
        AracCagrisi("gunluk_ozet", {}),
        adim_ozet,
        adim_disa_aktar,
        adim_son,
    ])
    r1 = c.post("/api/sohbet", json={"mesaj": "Yarın 10'da diş hekimi, bir de doğalgazı öde diye not al"}).json()
    assert r1["durum"] == "tamam" and [a["basarili"] for a in r1["araclar"]] == [True, True]
    sid = r1["sohbet_id"]

    r2 = c.post("/api/sohbet", json={"mesaj": "bugünkü notlarımı özetle", "sohbet_id": sid}).json()
    assert r2["durum"] == "tamam"
    assert "2 notun var" in r2["cevap"]
    assert "diş hekimi" in r2["cevap"] and "Doğalgaz faturasını öde (ılık su şikâyeti)" in r2["cevap"]
    # Önceki tur geçmişte: model ikinci turda ilk isteği de görüyor.
    assert any("diş hekimi" in (m.get("content") or "") for m in llm.cagrilar[2]["mesajlar"] if m["role"] == "user")

    r3 = c.post("/api/sohbet", json={"mesaj": "bunları Belgeler'e dışa aktar", "sohbet_id": sid}).json()
    assert r3["onay"]["arac"] == "notlari_disa_aktar"  # dosya yazan araç onay ister
    r4 = onayla(c, r3)
    yol = Path(r4["cevap"].split(": ", 1)[1])
    assert yol.parent == ortam["belgeler"] and yol.suffix == ".md"
    md = yol.read_text(encoding="utf-8")
    assert "Doğalgaz faturasını öde (ılık su şikâyeti)" in md and "diş hekimi" in md
    kesilme_yok(llm)


# ---------------------------------------------------------------- 3) PDF özetle (yükleme + parça parça okuma)


def _uzun_pdf(yol: Path, sayfa_sayisi: int) -> Path:
    sayfalar = []
    for i in range(1, sayfa_sayisi + 1):
        satirlar = [f"ISARET-{i:02d}"] + [f"Sayfa {i} satir {j}: rapor metni devam ediyor, olcum sonuclari ve aciklamalar."
                                          for j in range(14)]
        sayfalar.append(satirlar)
    return pdf_yaz(yol, sayfalar)


@pytest.mark.parametrize("sayfa_sayisi", [
    3,
    12,
    pytest.param(30, marks=pytest.mark.xfail(
        strict=True,
        reason="BİLİNEN SINIR (bilerek duruyor): dosya_oku ile 30 sayfa 4000'lik parçalarla ~10 okuma ister; "
               "adım sınırı 8 ve 8192 token bağlam yetmez. Özet için belge_ozetle kullanılır "
               "(test_senaryo_uzun_pdf_belge_ozetle ile).")),
])
def test_senaryo_pdf_yukle_ve_ozetle(web, ortam, tmp_path, sayfa_sayisi):
    kaynak = _uzun_pdf(tmp_path / "Rapor 2026 (son).pdf", sayfa_sayisi)
    gorulen: set[str] = set()

    def okuyucu(yol):
        def adim(mesajlar, araclar):
            if araclar is None:  # adım sınırı: araçsız özet istendi
                return f"Adım sınırı: {len(gorulen)} bölüm okunabildi."
            ham = arac_mesajlari(mesajlar)[-1]
            gorulen.update(re.findall(r"ISARET-\d\d", ham))
            m = re.search(r'"sonraki_baslangic": (\d+)', ham)
            if m:  # model "devamı var"ı görürse okumaya devam eder
                return AracCagrisi("dosya_oku", {"yol": yol, "baslangic": int(m.group(1))})
            return f"PDF {len(gorulen)} bölümden oluşuyor; özet: ölçüm sonuçları raporu."
        return adim

    c, llm = web([])
    with open(kaynak, "rb") as f:
        y = c.post("/api/yukle", files={"dosya": (kaynak.name, f, "application/pdf")})
    assert y.status_code == 200, y.text
    yol = y.json()["yol"]
    adim = okuyucu(yol)
    llm.senaryo = [AracCagrisi("dosya_oku", {"yol": yol})] + [adim] * 12

    r = c.post("/api/sohbet", json={"mesaj": f"Bu PDF'i özetle: {yol}"}).json()
    assert r["durum"] == "tamam", r
    beklenen = {f"ISARET-{i:02d}" for i in range(1, sayfa_sayisi + 1)}
    assert gorulen == beklenen, f"Model şu sayfaları hiç görmedi: {sorted(beklenen - gorulen)}"
    kesilme_yok(llm)
    # Ölçüm: modele son çağrıda giden toplam karakter (bağlam taşması riski için; token değil).
    son = llm.cagrilar[-1]["mesajlar"]
    toplam = sum(len(m.get("content") or "") for m in son)
    print(f"\n[ölçüm] {sayfa_sayisi} sayfa: {len(llm.cagrilar)} model çağrısı, son çağrıda {toplam} karakter mesaj")


def test_senaryo_uzun_pdf_belge_ozetle(web, ortam, tmp_path):
    """30 sayfalık PDF: yükle -> belge_ozetle (tek araç çağrısı) -> cevap. Her sayfa özete ulaşmalı,
    ajanın bağlamına sadece son özet girmeli."""
    kaynak = _uzun_pdf(tmp_path / "Rapor 2026 (son).pdf", 30)

    def model(mesajlar, araclar):
        if araclar is None:  # belge_ozetle'nin iç özet çağrısı: gördüğü işaretleri aktarır
            isaretler = sorted(set(re.findall(r"ISARET-\d\d", mesajlar[-1]["content"])))
            return "- " + " ".join(isaretler)
        sonuc = son_sonuc(mesajlar)
        return f"Özet ({sonuc['sayfa_sayisi']} sayfa): {sonuc['ozet']}"

    c, llm = web([])
    with open(kaynak, "rb") as f:
        yol = c.post("/api/yukle", files={"dosya": (kaynak.name, f, "application/pdf")}).json()["yol"]
    llm.senaryo = [AracCagrisi("belge_ozetle", {"yol": yol})] + [model] * 40
    r = c.post("/api/sohbet", json={"mesaj": f"Bu PDF'i özetle: {yol}"}).json()
    assert r["durum"] == "tamam", r
    assert set(re.findall(r"ISARET-\d\d", r["cevap"])) == {f"ISARET-{i:02d}" for i in range(1, 31)}
    kesilme_yok(llm)
    ajan_cagrilari = [x for x in llm.cagrilar if x["araclar"] is not None]
    assert len(ajan_cagrilari) == 2  # araç çağrısı + cevap (adım sınırına yaklaşmıyor)
    toplam = sum(len(m.get("content") or "") for m in ajan_cagrilari[-1]["mesajlar"])
    print(f"\n[ölçüm] 30 sayfa belge_ozetle: {len(llm.cagrilar)} model çağrısı, "
          f"ajanın son çağrısında {toplam} karakter mesaj")


# ---------------------------------------------------------------- 4) Masaüstünü türe göre düzenle


@pytest.fixture
def masaustu(ortam):
    m = ortam["disk"] / "Masaüstü"
    m.mkdir()
    for ad in ("rapor.pdf", "sunum.pptx", "tatil fotoğrafı.jpg", "bütçe.xlsx", "şarkı.mp3", "notlar.txt", "kurulum.exe"):
        (m / ad).write_bytes(b"x")
    (m / "Projeler").mkdir()
    (m / "Projeler" / "kod.py").write_text("print(1)", encoding="utf-8")
    return m


def _duzen_senaryosu(m: Path):
    def adim_oneri_cevap(mesajlar, araclar):
        s = son_sonuc(mesajlar)
        assert s["tasinacak_dosya"] == 7
        satirlar = ", ".join(f"{k}: {v}" for k, v in s["ozet"].items())
        return f"Öneri: {satirlar}. Uygulayayım mı?"

    return [
        AracCagrisi("klasor_duzen_onerisi", {"yol": str(m), "yontem": "tur"}),
        adim_oneri_cevap,
        AracCagrisi("klasor_duzenle_uygula", {"yol": str(m), "yontem": "tur"}),
        lambda mesajlar, araclar: f"{son_sonuc(mesajlar)['tasinan'] if json.loads(arac_mesajlari(mesajlar)[-1])['basarili'] else 0} dosya taşındı.",
    ]


def test_senaryo_masaustu_duzenle_oneri_onay_uygula(web, ortam, masaustu):
    c, llm = web(_duzen_senaryosu(masaustu))
    r1 = c.post("/api/sohbet", json={"mesaj": "Masaüstünü türe göre düzenle"}).json()
    # 1. tur: sadece öneri, hiçbir şey taşınmadı, onay sorulmadı (öneri değişiklik yapmaz).
    assert r1["durum"] == "tamam" and r1["onay"] is None
    assert r1["cevap"].startswith("Öneri: ") and "Uygulayayım mı?" in r1["cevap"]
    assert (masaustu / "rapor.pdf").exists()

    r2 = c.post("/api/sohbet", json={"mesaj": "evet uygula", "sohbet_id": r1["sohbet_id"]}).json()
    assert r2["onay"]["arac"] == "klasor_duzenle_uygula"
    assert (masaustu / "rapor.pdf").exists()  # onaydan önce dokunulmadı
    r3 = onayla(c, r2)
    assert r3["cevap"] == "7 dosya taşındı."
    kalan = sorted(p.name for p in masaustu.iterdir())
    assert "rapor.pdf" not in kalan and "Projeler" in kalan
    assert (masaustu / "Projeler" / "kod.py").exists()  # alt klasöre dokunulmadı
    tasinanlar = sorted(str(p.relative_to(masaustu)) for p in masaustu.rglob("*") if p.is_file())
    assert len(tasinanlar) == 8  # 7 taşınan + Projeler/kod.py; hiçbir dosya kaybolmadı
    assert any("tatil fotoğrafı.jpg" in t for t in tasinanlar) and any("şarkı.mp3" in t for t in tasinanlar)
    log = islemleri_oku(ortam["ayarlar"])
    assert sum(1 for k in log if k["islem"] == "klasor_duzenle") == 7  # her taşıma ayrı loglandı
    kesilme_yok(llm)


def test_senaryo_masaustu_reddedilirse_hicbir_sey_tasinmaz(web, masaustu):
    c, _ = web(_duzen_senaryosu(masaustu))
    r1 = c.post("/api/sohbet", json={"mesaj": "Masaüstünü düzenle"}).json()
    r2 = c.post("/api/sohbet", json={"mesaj": "uygula", "sohbet_id": r1["sohbet_id"]}).json()
    r3 = onayla(c, r2, evet=False)
    assert r3["cevap"] == "0 dosya taşındı."
    assert sorted(p.name for p in masaustu.iterdir()) == sorted(
        ["rapor.pdf", "sunum.pptx", "tatil fotoğrafı.jpg", "bütçe.xlsx", "şarkı.mp3", "notlar.txt", "kurulum.exe", "Projeler"])


def test_senaryo_buyuk_klasor_onerisi_modele_kesilmeden_gider(web, ortam):
    """150 dosyalı klasörün düzen önerisi: plan uzun olsa da modele giden JSON kesilmemeli."""
    m = ortam["disk"] / "Indirilenler"
    m.mkdir()
    for i in range(150):
        (m / f"uzun_bir_dosya_adi_ornegi_{i:03d}.{['pdf', 'jpg', 'docx'][i % 3]}").write_bytes(b"x")
    c, llm = web([
        AracCagrisi("klasor_duzen_onerisi", {"yol": str(m)}),
        lambda mesajlar, araclar: f"{son_sonuc(mesajlar)['tasinacak_dosya']} dosya için öneri hazır.",
    ])
    r = c.post("/api/sohbet", json={"mesaj": "İndirilenler'i düzenle"}).json()
    assert r["cevap"] == "150 dosya için öneri hazır."
    kesilme_yok(llm)


def test_senaryo_onay_kutusu_tasinacaklari_listeler_yeni_dosyaya_dokunmaz(web, ortam, masaustu):
    """Öneri ile onay arasında gelen dosya onay listesinde yok ve taşınmıyor (NEXT_ACTIONS #23)."""
    c, llm = web(_duzen_senaryosu(masaustu))
    r1 = c.post("/api/sohbet", json={"mesaj": "Masaüstünü türe göre düzenle"}).json()
    (masaustu / "sonradan indirilen.pdf").write_bytes(b"yeni")
    r2 = c.post("/api/sohbet", json={"mesaj": "evet uygula", "sohbet_id": r1["sohbet_id"]}).json()
    o = r2["onay"]["onizleme"]
    assert "7 dosya taşınacak" in o["baslik"] and len(o["satirlar"]) == 7
    assert not any("sonradan" in s for s in o["satirlar"])
    assert any(s.startswith("tatil fotoğrafı.jpg") for s in o["satirlar"])
    r3 = onayla(c, r2)
    assert r3["cevap"] == "7 dosya taşındı."
    assert (masaustu / "sonradan indirilen.pdf").is_file()
    kesilme_yok(llm)


def test_senaryo_onizleme_hatasi_onayi_bozmaz(web, masaustu):
    """Öneri yokken uygula istenirse: onay kutusu hatayı gösterir, onaylansa da hiçbir şey taşınmaz."""
    c, _ = web([
        AracCagrisi("klasor_duzenle_uygula", {"yol": str(masaustu)}),
        lambda mesajlar, araclar: json.loads(arac_mesajlari(mesajlar)[-1]).get("hata", ""),
    ])
    r1 = c.post("/api/sohbet", json={"mesaj": "Masaüstünü düzenle"}).json()
    assert r1["durum"] == "onay_bekliyor"
    assert r1["onay"]["onizleme"]["hata"] and "öneri yok" in r1["onay"]["onizleme"]["baslik"]
    r2 = onayla(c, r1)
    assert "öneri yok" in r2["cevap"]
    assert (masaustu / "rapor.pdf").is_file()
