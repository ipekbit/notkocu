"""
Çıktı doğrulama (output parsing ve validation katmanı).

LLM çıktısına körü körüne güvenmiyoruz. Üretilen quiz:
  1) JSON olarak ayrıştırılabiliyor mu?
  2) Beklenen şemaya uyuyor mu?
  3) Notlara dayanıyor mu? (kaynak_alinti gerçekten notlarda geçiyor mu?)
kontrollerinden geçirilir. Aynı fonksiyonlar hem uygulamada hem testlerde kullanılır.
"""

import json
import re
from collections import Counter

SECENEK_HARFLERI = ["A", "B", "C", "D"]
ZORLUKLAR = ["kolay", "orta", "zor"]
BILISSEL_DUZEYLER = ["hatırlama", "anlama", "uygulama", "analiz"]

# ── Structured Output şeması (Groq strict json_schema için) ─────────────────
# Strict modda: her alan "required" içinde olmalı, her nesnede additionalProperties=false
QUIZ_SEMASI = {
    "type": "object",
    "additionalProperties": False,
    "required": ["uyari", "sorular"],
    "properties": {
        "uyari": {"type": ["string", "null"]},
        "sorular": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "soru", "secenekler", "dogru_cevap", "aciklama",
                             "kaynak_alinti", "zorluk", "bilissel_duzey"],
                "properties": {
                    "id": {"type": "integer"},
                    "soru": {"type": "string"},
                    "secenekler": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": SECENEK_HARFLERI,
                        "properties": {h: {"type": "string"} for h in SECENEK_HARFLERI},
                    },
                    "dogru_cevap": {"type": "string", "enum": SECENEK_HARFLERI},
                    "aciklama": {"type": "string"},
                    "kaynak_alinti": {"type": "string"},
                    "zorluk": {"type": "string", "enum": ZORLUKLAR},
                    "bilissel_duzey": {"type": "string", "enum": BILISSEL_DUZEYLER},
                },
            },
        },
    },
}


def json_ayikla(metin: str):
    """Model çıktısından JSON nesnesini çıkarır. Başarısızsa None döner.
    Model bazen JSON'u ```json ... ``` bloğu içine veya açıklama metniyle birlikte yazar."""
    if not metin:
        return None
    try:
        return json.loads(metin)
    except json.JSONDecodeError:
        pass
    # ```json ... ``` bloğu
    blok = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", metin, re.DOTALL)
    if blok:
        try:
            return json.loads(blok.group(1))
        except json.JSONDecodeError:
            pass
    # İlk { ile son } arası
    bas, son = metin.find("{"), metin.rfind("}")
    if bas != -1 and son > bas:
        try:
            return json.loads(metin[bas:son + 1])
        except json.JSONDecodeError:
            pass
    return None


# ── Metin normalizasyonu (Türkçe karakterlere dikkat) ───────────────────────
def normalize(metin: str) -> list[str]:
    metin = metin.replace("İ", "i").replace("I", "ı").lower()
    metin = re.sub(r"[^\wçğıöşü]+", " ", metin)
    return metin.split()


def kaynak_ortusmesi(alinti: str, kaynak: str) -> float:
    """Alıntının kelimelerinin yüzde kaçı kaynak metinde geçiyor? (0.0 - 1.0)
    Halüsinasyon göstergesi: düşük örtüşme = model notlarda olmayan bir şey uydurmuş olabilir."""
    alinti_kelimeleri = normalize(alinti)
    if not alinti_kelimeleri:
        return 0.0
    kaynak_kelimeleri = set(normalize(kaynak))
    eslesen = sum(1 for k in alinti_kelimeleri if k in kaynak_kelimeleri)
    return round(eslesen / len(alinti_kelimeleri), 3)


def soru_hatalari(soru: dict) -> list[str]:
    """Tek bir sorunun şema hatalarını listeler. Boş liste = soru geçerli."""
    hatalar = []
    if not isinstance(soru, dict):
        return ["soru bir nesne değil"]
    if not str(soru.get("soru", "")).strip():
        hatalar.append("soru metni boş")
    secenekler = soru.get("secenekler")
    if not isinstance(secenekler, dict) or sorted(secenekler.keys()) != SECENEK_HARFLERI:
        hatalar.append("seçenekler A-B-C-D olmalı")
    else:
        degerler = [str(v).strip().lower() for v in secenekler.values()]
        if len(set(degerler)) < 4:
            hatalar.append("aynı seçenek tekrar ediyor")
        if any(not d for d in degerler):
            hatalar.append("boş seçenek var")
    if soru.get("dogru_cevap") not in SECENEK_HARFLERI:
        hatalar.append("dogru_cevap A/B/C/D değil")
    if not str(soru.get("aciklama", "")).strip():
        hatalar.append("açıklama yok")
    if not str(soru.get("kaynak_alinti", "")).strip():
        hatalar.append("kaynak alıntı yok")
    if soru.get("zorluk") not in ZORLUKLAR:
        hatalar.append("zorluk geçersiz")
    if soru.get("bilissel_duzey") not in BILISSEL_DUZEYLER:
        hatalar.append("bilişsel düzey geçersiz")
    return hatalar


def quiz_degerlendir(veri, kaynak: str, beklenen_sayi: int) -> dict:
    """Quiz çıktısı için otomatik metrikleri hesaplar.
    Bu metrikler prompt versiyonlarını karşılaştırmada kullanılır."""
    sonuc = {
        "json_gecerli": veri is not None,
        "soru_sayisi": 0,
        "sayi_dogru": False,
        "sema_uyum_orani": 0.0,
        "kaynak_ortusme_ort": 0.0,
        "dayanaksiz_soru": 0,
        "tekrar_eden_soru": 0,
        "ayni_alintiya_dayanan": 0,
        "cevap_dagilimi": "",
        "uyari": None,
        "hatalar": [],
    }
    if not isinstance(veri, dict) or not isinstance(veri.get("sorular"), list):
        sonuc["hatalar"].append("JSON yok ya da 'sorular' listesi yok")
        return sonuc

    sorular = veri["sorular"]
    sonuc["soru_sayisi"] = len(sorular)
    sonuc["sayi_dogru"] = len(sorular) == beklenen_sayi
    sonuc["uyari"] = veri.get("uyari")
    if not sorular:
        return sonuc

    gecerli = 0
    ortusmeler = []
    for i, s in enumerate(sorular, 1):
        h = soru_hatalari(s)
        if not h:
            gecerli += 1
        else:
            sonuc["hatalar"].append(f"Soru {i}: " + ", ".join(h))
        if isinstance(s, dict):
            o = kaynak_ortusmesi(str(s.get("kaynak_alinti", "")), kaynak)
            ortusmeler.append(o)
            if o < 0.6:
                sonuc["dayanaksiz_soru"] += 1

    sonuc["sema_uyum_orani"] = round(gecerli / len(sorular), 3)
    sonuc["kaynak_ortusme_ort"] = round(sum(ortusmeler) / len(ortusmeler), 3) if ortusmeler else 0.0

    metinler = [" ".join(normalize(str(s.get("soru", "")))) for s in sorular if isinstance(s, dict)]
    sonuc["tekrar_eden_soru"] = len(metinler) - len(set(metinler))

    # Aynı kaynak cümleye dayanan fazladan soru sayısı.
    # Testte v2, 3 cümlelik nottan 10 soru üretti: alıntılar notlarda geçtiği için kaynak örtüşmesi 1.0 çıktı,
    # ama 10 soru aynı 3 cümleye dayanıyordu ve çoğu notlarda olmayan konulara giriyordu.
    # Bu metrik o "notu doldurma" davranışını yakalar.
    alintilar = [" ".join(normalize(str(s.get("kaynak_alinti", "")))) for s in sorular if isinstance(s, dict)]
    alintilar = [a for a in alintilar if a]
    sonuc["ayni_alintiya_dayanan"] = len(alintilar) - len(set(alintilar))

    cevaplar = Counter(s.get("dogru_cevap") for s in sorular if isinstance(s, dict))
    sonuc["cevap_dagilimi"] = " ".join(f"{h}:{cevaplar.get(h, 0)}" for h in SECENEK_HARFLERI)
    return sonuc


# ── Özet için basit metrikler ───────────────────────────────────────────────
OZET_BASLIKLARI = ["Ana Fikir", "Temel Kavramlar", "Önemli Noktalar", "Sık Karıştırılanlar", "Tekrar Kartları"]


def ozet_degerlendir(ozet: str, kaynak: str) -> dict:
    kelime_ozet = len(normalize(ozet))
    kelime_kaynak = max(len(normalize(kaynak)), 1)
    bulunan = [b for b in OZET_BASLIKLARI if b.lower() in ozet.lower()]
    return {
        "ozet_kelime": kelime_ozet,
        "sikistirma_orani": round(kelime_ozet / kelime_kaynak, 2),
        "baslik_uyumu": round(len(bulunan) / len(OZET_BASLIKLARI), 2),
        "notlarda_yok_isareti": ozet.count("[notlarda yok]"),
    }
