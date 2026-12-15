"""
LLM katmanı: Groq API ile konuşan tek yer.

Derste gördüğümüz yapı (Demo 3, Demo 4, Demo 10) temel alındı:
  - groq kütüphanesi ile chat.completions çağrısı
  - system + user mesajları
  - Rate limit (429) için exponential backoff
  - Süre ve token kullanımının ölçülmesi
"""

import os
import time
from dataclasses import dataclass

from groq import Groq, RateLimitError, APIConnectionError, APIStatusError

# ── Model seçimi ───────────────────────────────────────────────────────────
# Llama 3.x modelleri Groq ücretsiz katmanında Ağustos 2026'da kapatıldı.
# Groq'un önerdiği yerine geçen model openai/gpt-oss-120b'dir.
# Ayrıca gpt-oss modelleri "strict" JSON Schema (constrained decoding) destekler.
VARSAYILAN_MODEL = "openai/gpt-oss-120b"
MODELLER = [
    "openai/gpt-oss-120b",  # Ana model: kaliteli, strict JSON Schema destekli
    "openai/gpt-oss-20b",   # Küçük/hızlı model: karşılaştırma için
    "qwen/qwen3.8-27b",     # Farklı model ailesi: karşılaştırma için
]


# 429 (rate limit) durumunda kaç kez tekrar deneneceği.
# Değerlendirme scripti çok sayıda istek attığı için bu değeri artırır.
MAX_DENEME = 3


@dataclass
class LLMYaniti:
    """Bir API çağrısının sonucu ve metrikleri."""
    metin: str
    model: str
    input_token: int
    output_token: int
    sure_sn: float


def istemci_olustur(api_key: str | None = None) -> Groq:
    """API key parametre olarak verilmezse GROQ_API_KEY ortam değişkeninden okunur.
    Güvenlik: anahtar asla kodun içine yazılmaz."""
    anahtar = api_key or os.environ.get("GROQ_API_KEY")
    if not anahtar:
        raise ValueError("GROQ_API_KEY bulunamadı. Ortam değişkeni olarak ya da arayüzden girin.")
    return Groq(api_key=anahtar)


def llm_cagir(
    istemci: Groq,
    system: str,
    user: str,
    model: str = VARSAYILAN_MODEL,
    temperature: float = 0.2,
    max_tokens: int = 4096,
    response_format: dict | None = None,
    max_deneme: int | None = None,
) -> LLMYaniti:
    """
    Tek bir chat completion çağrısı yapar.

    response_format:
      None                          -> serbest metin (v1 promptlar)
      {"type": "json_object"}       -> JSON modu: geçerli JSON garanti, şema garanti değil (v2)
      {"type": "json_schema", ...}  -> Structured Output: şemaya uyum garanti (v3, strict)
    """
    max_deneme = max_deneme or MAX_DENEME
    mesajlar = []
    if system:
        mesajlar.append({"role": "system", "content": system})
    mesajlar.append({"role": "user", "content": user})

    parametreler = dict(
        model=model,
        messages=mesajlar,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    if response_format:
        parametreler["response_format"] = response_format

    for deneme in range(max_deneme):
        try:
            baslangic = time.time()
            yanit = istemci.chat.completions.create(**parametreler)
            sure = round(time.time() - baslangic, 2)
            return LLMYaniti(
                metin=yanit.choices[0].message.content or "",
                model=model,
                input_token=yanit.usage.prompt_tokens,
                output_token=yanit.usage.completion_tokens,
                sure_sn=sure,
            )

        except RateLimitError:
            # 429: bekle ve tekrar dene (2s -> 4s -> 8s -> ...)
            if deneme == max_deneme - 1:
                raise
            time.sleep(2 ** (deneme + 1))

        except APIConnectionError:
            if deneme == max_deneme - 1:
                raise
            time.sleep(2)

        except APIStatusError as e:
            # 401: anahtar hatalı, tekrar denemek anlamsız
            # 400: istek/şema hatası; tekrar denemek anlamsız
            if e.status_code >= 500 and deneme < max_deneme - 1:
                time.sleep(2)
                continue
            raise

    raise RuntimeError("API çağrısı başarısız oldu.")
