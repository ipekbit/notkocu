"""
API anahtarı gerektirmeyen testler: doğrulama, prompt yükleme ve RAG katmanı.
Çalıştırma:  pytest -q
"""

import json

from core.dogrulama import json_ayikla, quiz_degerlendir, kaynak_ortusmesi, soru_hatalari, ozet_degerlendir
from core.prompts import hazirla, PROMPT_KLASORU
from core.rag import parcala, NotIndeksi, kaynak_atiflari

NOTLAR = ("Yığın (stack), son giren ilk çıkar prensibiyle çalışan bir veri yapısıdır. "
          "Kuyruk ise ilk giren ilk çıkar prensibiyle çalışır.")

IYI_SORU = {
    "id": 1, "soru": "Yığın hangi prensiple çalışır?",
    "secenekler": {"A": "İlk giren ilk çıkar", "B": "Son giren ilk çıkar", "C": "Rastgele", "D": "Önceliğe göre"},
    "dogru_cevap": "B", "aciklama": "Notlara göre yığın LIFO çalışır.",
    "kaynak_alinti": "son giren ilk çıkar prensibiyle çalışan bir veri yapısıdır",
    "zorluk": "kolay", "bilissel_duzey": "hatırlama",
}


def test_json_ayikla_duz_ve_kod_blogu():
    assert json_ayikla('{"a": 1}') == {"a": 1}
    assert json_ayikla('İşte sonuç:\n```json\n{"a": 2}\n```') == {"a": 2}
    assert json_ayikla('Açıklama {"a": 3} son') == {"a": 3}
    assert json_ayikla("1. Soru: ... A) ... B) ...") is None


def test_gecerli_soru_hatasiz():
    assert soru_hatalari(IYI_SORU) == []


def test_bozuk_soru_yakalanir():
    bozuk = dict(IYI_SORU, dogru_cevap="E", secenekler={"A": "x", "B": "x", "C": "y", "D": "z"})
    hatalar = soru_hatalari(bozuk)
    assert any("dogru_cevap" in h for h in hatalar)
    assert any("tekrar" in h for h in hatalar)


def test_kaynak_ortusmesi_turkce():
    assert kaynak_ortusmesi("SON GİREN İLK ÇIKAR", NOTLAR) == 1.0
    assert kaynak_ortusmesi("Newton 1643 yılında doğdu", NOTLAR) < 0.3


def test_quiz_degerlendir():
    uydurma = dict(IYI_SORU, id=2, soru="Başka soru", kaynak_alinti="Kuantum bilgisayarlar qubit kullanır")
    m = quiz_degerlendir({"uyari": None, "sorular": [IYI_SORU, uydurma]}, NOTLAR, 2)
    assert m["json_gecerli"] and m["sayi_dogru"]
    assert m["sema_uyum_orani"] == 1.0
    assert m["dayanaksiz_soru"] == 1
    assert m["cevap_dagilimi"] == "A:0 B:2 C:0 D:0"
    assert quiz_degerlendir(None, NOTLAR, 5)["json_gecerli"] is False


def test_tum_prompt_dosyalari_yuklenir_ve_doldurulur():
    for dosya in PROMPT_KLASORU.glob("*.md"):
        if dosya.name == "README.md":
            continue
        system, user = hazirla(dosya.stem, NOTLAR="NOT", SORU_SAYISI=5, KAVRAMLAR="K",
                               TASLAK="T", BAGLAM="B", SORU="S",
                               MAX_KELIME=1, MAX_KAVRAM=1, MAX_MADDE=1, MAX_KART=1)
        assert user, dosya.name
        assert "{{" not in system + user, f"{dosya.name}: doldurulmamış yer tutucu"


def test_parcalama_ve_arama():
    metin = " ".join(f"kelime{i}" for i in range(300))
    parcalar = parcala(metin, 120, 30)
    assert len(parcalar) == 3
    assert parcalar[0].split()[-30:] == parcalar[1].split()[:30]  # örtüşme

    indeks = NotIndeksi("Fotosentez kloroplastta olur. " * 20 + "Solunum mitokondride gerçekleşir. " * 20)
    en_iyi = indeks.ara("mitokondri solunum", k=1)[0]
    assert "mitokondri" in en_iyi[1].lower()


def test_atif_bulma():
    assert kaynak_atiflari("Bilgi [Parça 2] ve [Parça 5].") == [2, 5]


def test_ozet_baslik_uyumu():
    ozet = "## Ana Fikir\n...\n## Temel Kavramlar\n...\n## Önemli Noktalar"
    assert ozet_degerlendir(ozet, NOTLAR)["baslik_uyumu"] == 0.6


def test_senaryo_dosyasi_gecerli():
    from evaluation.degerlendir import SENARYO_DOSYASI, KLASOR
    veri = json.loads(SENARYO_DOSYASI.read_text(encoding="utf-8"))
    for s in veri["senaryolar"]:
        assert (KLASOR / "senaryolar" / s["dosya"]).exists()


def test_ayni_alintiya_dayanan_soru_sayilir():
    s2 = dict(IYI_SORU, id=2, soru="Yığının çalışma prensibi nedir?")  # aynı alıntı
    m = quiz_degerlendir({"uyari": None, "sorular": [IYI_SORU, s2]}, NOTLAR, 2)
    assert m["ayni_alintiya_dayanan"] == 1


def test_ozet_sinirlari():
    from core.gorevler import ozet_sinirlari
    s = ozet_sinirlari("kelime " * 300)
    assert s["MAX_KELIME"] == 150 and s["MAX_KART"] == 3
    assert ozet_sinirlari("kısa not")["MAX_KELIME"] == 80


def test_v4_sema_hatasinda_yedek_moda_gecer():
    """Groq json_validate_failed verirse v4 iki kez strict dener, sonra JSON moduna düşer."""
    import types
    import httpx
    from groq import BadRequestError
    from core.gorevler import quiz_uret

    cagrilar = []

    class SahteIstemci:
        def __init__(self):
            self.chat = types.SimpleNamespace(completions=self)

        def create(self, **kw):
            cagrilar.append(kw["response_format"]["type"])
            if kw["response_format"]["type"] == "json_schema":
                yanit = httpx.Response(400, request=httpx.Request("POST", "https://x"))
                raise BadRequestError("json_validate_failed", response=yanit, body=None)
            icerik = json.dumps({"uyari": None, "sorular": [IYI_SORU]}, ensure_ascii=False)
            return types.SimpleNamespace(
                choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=icerik))],
                usage=types.SimpleNamespace(prompt_tokens=10, completion_tokens=5))

    sonuc = quiz_uret(SahteIstemci(), NOTLAR, 1, "v4", "openai/gpt-oss-120b")
    assert cagrilar == ["json_schema", "json_schema", "json_object"]
    assert sonuc.veri["sorular"][0]["dogru_cevap"] == "B"
    assert sonuc.adimlar[-1]["adim"] == "quiz_v4_json_modu_yedek"
