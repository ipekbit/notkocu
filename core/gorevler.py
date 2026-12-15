"""
Uygulamanın görevleri: özet, quiz (tek adım / prompt zinciri) ve notlara soru sorma (RAG).

Uygulama (app.py) ve değerlendirme scripti (evaluation/degerlendir.py) aynı fonksiyonları kullanır;
böylece testte ölçtüğümüz şey, kullanıcının arayüzde gördüğü şeyin aynısıdır.
"""

import json
from dataclasses import dataclass, field

from core.llm import llm_cagir, LLMYaniti, VARSAYILAN_MODEL
from core.prompts import hazirla
from core.dogrulama import json_ayikla, QUIZ_SEMASI
from core.rag import NotIndeksi, baglam_metni

# Çok uzun notlar context window'u ve token maliyetini şişirir (bkz. W1 "Uzun Bağlam Problemi").
MAX_NOT_KARAKTER = 15000

VERSIYONLAR = ["v1", "v2", "v3"]

VERSIYON_ACIKLAMALARI = {
    "v1": "Zero-shot, system prompt yok, serbest metin çıktı (başlangıç noktası)",
    "v2": "Role prompting + system prompt + JSON modu (json_object)",
    "v3": "Tam şablon (rol/görev/bağlam/kısıt/format/başarı kriteri) + few-shot + strict JSON Schema",
}


@dataclass
class GorevSonucu:
    """Bir görevin çıktısı + hangi promptlarla ve ne maliyetle üretildiği."""
    cikti: str                                   # modelin ham metin çıktısı (son adım)
    veri: dict | None = None                     # ayrıştırılmış JSON (varsa)
    adimlar: list[dict] = field(default_factory=list)  # her LLM çağrısının prompt + metrikleri

    @property
    def toplam_token(self) -> int:
        return sum(a["input_token"] + a["output_token"] for a in self.adimlar)

    @property
    def toplam_sure(self) -> float:
        return round(sum(a["sure_sn"] for a in self.adimlar), 2)


def notlari_kisalt(notlar: str) -> tuple[str, bool]:
    """Notlar çok uzunsa keser. (metin, kesildi_mi) döndürür."""
    notlar = notlar.strip()
    if len(notlar) <= MAX_NOT_KARAKTER:
        return notlar, False
    return notlar[:MAX_NOT_KARAKTER], True


def _schema_format(model: str) -> dict:
    """v3 için Structured Output ayarı.
    gpt-oss modelleri strict modu (constrained decoding) destekler; diğerlerinde JSON modu kullanılır."""
    if model.startswith("openai/gpt-oss"):
        return {
            "type": "json_schema",
            "json_schema": {"name": "quiz", "strict": True, "schema": QUIZ_SEMASI},
        }
    return {"type": "json_object"}


def _adim_kaydi(ad: str, system: str, user: str, yanit: LLMYaniti) -> dict:
    return {
        "adim": ad,
        "system": system,
        "user": user,
        "cikti": yanit.metin,
        "model": yanit.model,
        "input_token": yanit.input_token,
        "output_token": yanit.output_token,
        "sure_sn": yanit.sure_sn,
    }


# ── 1) ÖZET ────────────────────────────────────────────────────────────────
def ozet_uret(istemci, notlar: str, versiyon: str = "v3",
              model: str = VARSAYILAN_MODEL, temperature: float = 0.3) -> GorevSonucu:
    system, user = hazirla(f"ozet_{versiyon}", NOTLAR=notlar)
    yanit = llm_cagir(istemci, system, user, model=model, temperature=temperature, max_tokens=3000)
    return GorevSonucu(cikti=yanit.metin, adimlar=[_adim_kaydi(f"ozet_{versiyon}", system, user, yanit)])


# ── 2) QUIZ: tek adım ──────────────────────────────────────────────────────
def quiz_uret(istemci, notlar: str, soru_sayisi: int = 5, versiyon: str = "v3",
              model: str = VARSAYILAN_MODEL, temperature: float = 0.3) -> GorevSonucu:
    system, user = hazirla(f"quiz_{versiyon}", NOTLAR=notlar, SORU_SAYISI=soru_sayisi)

    if versiyon == "v1":
        response_format = None                      # serbest metin
    elif versiyon == "v2":
        response_format = {"type": "json_object"}   # JSON modu
    else:
        response_format = _schema_format(model)     # Structured Output

    yanit = llm_cagir(istemci, system, user, model=model, temperature=temperature,
                      max_tokens=6000, response_format=response_format)
    return GorevSonucu(
        cikti=yanit.metin,
        veri=json_ayikla(yanit.metin),
        adimlar=[_adim_kaydi(f"quiz_{versiyon}", system, user, yanit)],
    )


# ── 3) QUIZ: prompt zinciri (kavram çıkar -> soru üret -> denetle) ──────────
def quiz_zinciri(istemci, notlar: str, soru_sayisi: int = 5,
                 model: str = VARSAYILAN_MODEL, temperature: float = 0.3) -> GorevSonucu:
    adimlar = []

    # Adım 1: Kavram çıkarma
    s1, u1 = hazirla("zincir_1_kavram", NOTLAR=notlar)
    y1 = llm_cagir(istemci, s1, u1, model=model, temperature=0.1, max_tokens=3000,
                   response_format={"type": "json_object"})
    adimlar.append(_adim_kaydi("1_kavram_cikarma", s1, u1, y1))
    kavramlar = json_ayikla(y1.metin) or {"kavramlar": []}

    # Adım 2: Kavramlardan soru üretme
    s2, u2 = hazirla("zincir_2_soru", NOTLAR=notlar, SORU_SAYISI=soru_sayisi,
                     KAVRAMLAR=json.dumps(kavramlar, ensure_ascii=False, indent=1))
    y2 = llm_cagir(istemci, s2, u2, model=model, temperature=temperature, max_tokens=6000,
                   response_format=_schema_format(model))
    adimlar.append(_adim_kaydi("2_soru_uretme", s2, u2, y2))

    # Adım 3: Denetim (self-critique). Taslak bozuksa denetim yapmadan taslağı döndür.
    taslak = json_ayikla(y2.metin)
    if taslak is None:
        return GorevSonucu(cikti=y2.metin, veri=None, adimlar=adimlar)

    s3, u3 = hazirla("zincir_3_denetim", NOTLAR=notlar,
                     TASLAK=json.dumps(taslak, ensure_ascii=False, indent=1))
    y3 = llm_cagir(istemci, s3, u3, model=model, temperature=0.1, max_tokens=6000,
                   response_format=_schema_format(model))
    adimlar.append(_adim_kaydi("3_denetim", s3, u3, y3))

    son = json_ayikla(y3.metin) or taslak  # denetim bozulursa taslağa geri dön
    return GorevSonucu(cikti=y3.metin, veri=son, adimlar=adimlar)


# ── 4) NOTLARA SORU SOR (RAG) ──────────────────────────────────────────────
def soru_cevapla(istemci, indeks: NotIndeksi | None, soru: str, rag: bool = True,
                 model: str = VARSAYILAN_MODEL, k: int = 3) -> tuple[GorevSonucu, list]:
    """rag=False: model yalnızca kendi bilgisiyle cevaplar (karşılaştırma için).
    rag=True : notlardan en ilgili k parça bulunur ve bağlam olarak verilir."""
    if rag and indeks is not None:
        bulunanlar = indeks.ara(soru, k=k)
        system, user = hazirla("rag_cevap_v2", BAGLAM=baglam_metni(bulunanlar), SORU=soru)
        ad = "rag_cevap_v2"
    else:
        bulunanlar = []
        system, user = hazirla("rag_cevap_v1", SORU=soru)
        ad = "rag_cevap_v1"
    yanit = llm_cagir(istemci, system, user, model=model, temperature=0.1, max_tokens=1500)
    return GorevSonucu(cikti=yanit.metin, adimlar=[_adim_kaydi(ad, system, user, yanit)]), bulunanlar
