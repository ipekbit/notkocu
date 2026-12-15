"""
Basit RAG (Retrieval Augmented Generation) katmanı.

Akış:
  1) Chunking   : Notlar örtüşen küçük parçalara bölünür.
  2) İndeksleme : Her parça TF-IDF vektörüne dönüştürülür.
  3) Retrieval  : Kullanıcının sorusuna en benzer k parça kosinüs benzerliği ile bulunur.
  4) Generation : Sadece bu parçalar bağlam olarak modele verilir (bkz. prompts/rag_cevap_v2.md).

Not: Groq embedding modeli sunmadığı için anlamsal embedding yerine TF-IDF kullanıldı.
Tek bir ders notu için bu yeterli ve ek bir servis/model gerektirmiyor.
"""

import re

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def parcala(metin: str, parca_kelime: int = 120, ortusme_kelime: int = 30) -> list[str]:
    """Metni ~parca_kelime uzunluğunda, birbiriyle ortusme_kelime kadar örtüşen parçalara böler.
    Örtüşme, bir cümlenin iki parçanın arasında bölünüp anlamını kaybetmesini azaltır."""
    kelimeler = metin.split()
    if not kelimeler:
        return []
    adim = max(parca_kelime - ortusme_kelime, 1)
    parcalar = []
    for bas in range(0, len(kelimeler), adim):
        parca = " ".join(kelimeler[bas:bas + parca_kelime])
        parcalar.append(parca)
        if bas + parca_kelime >= len(kelimeler):
            break
    return parcalar


def _kucult(metin: str) -> str:
    return metin.replace("İ", "i").replace("I", "ı").lower()


class NotIndeksi:
    """Notların aranabilir hâli."""

    def __init__(self, metin: str):
        self.parcalar = parcala(metin)
        self.vektorlestirici = TfidfVectorizer(preprocessor=_kucult, token_pattern=r"(?u)\b\w\w+\b")
        self.matris = self.vektorlestirici.fit_transform(self.parcalar) if self.parcalar else None

    def ara(self, soru: str, k: int = 3) -> list[tuple[int, str, float]]:
        """Soruya en benzer k parçayı (parça_no, metin, skor) olarak döndürür."""
        if self.matris is None:
            return []
        soru_vektoru = self.vektorlestirici.transform([soru])
        skorlar = cosine_similarity(soru_vektoru, self.matris)[0]
        sirali = skorlar.argsort()[::-1][:k]
        return [(int(i) + 1, self.parcalar[i], round(float(skorlar[i]), 3)) for i in sirali]


def baglam_metni(sonuclar: list[tuple[int, str, float]]) -> str:
    """Bulunan parçaları modele verilecek bağlam metnine çevirir."""
    return "\n\n".join(f"[Parça {no}]\n{metin}" for no, metin, _ in sonuclar)


def kaynak_atiflari(cevap: str) -> list[int]:
    """Cevapta geçen [Parça N] atıflarını bulur."""
    return sorted({int(n) for n in re.findall(r"Parça\s*(\d+)", cevap)})
