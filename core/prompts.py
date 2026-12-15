"""
Prompt yönetimi.

Promptlar kodun içinde değil, prompts/ klasöründe ayrı dosyalarda tutulur.
Böylece:
  - Her versiyon (v1, v2, v3) ayrı dosya olarak saklanır ve karşılaştırılabilir
  - Promptu değiştirmek için kodu değiştirmek gerekmez (prompt versiyonlama)

Dosya biçimi:
    ---SYSTEM---
    (system prompt)
    ---USER---
    (user prompt şablonu, {{DEGISKEN}} yer tutucularıyla)
"""

from pathlib import Path

PROMPT_KLASORU = Path(__file__).resolve().parent.parent / "prompts"


def prompt_yukle(ad: str) -> tuple[str, str]:
    """prompts/<ad>.md dosyasını okuyup (system, user_sablonu) döndürür."""
    yol = PROMPT_KLASORU / f"{ad}.md"
    icerik = yol.read_text(encoding="utf-8")

    if "---USER---" not in icerik:
        raise ValueError(f"{yol.name}: ---USER--- bölümü yok")

    ust, user = icerik.split("---USER---", 1)
    system = ust.split("---SYSTEM---", 1)[1] if "---SYSTEM---" in ust else ""
    return system.strip(), user.strip()


def doldur(sablon: str, **degerler) -> str:
    """{{AD}} biçimindeki yer tutucuları doldurur.
    Python'un format() fonksiyonu yerine bunu kullanıyoruz çünkü
    promptlardaki JSON örnekleri { } karakterleri içeriyor."""
    for anahtar, deger in degerler.items():
        sablon = sablon.replace("{{" + anahtar + "}}", str(deger))
    return sablon


def hazirla(ad: str, **degerler) -> tuple[str, str]:
    """Promptu yükler ve hem system hem user kısmındaki yer tutucuları doldurur."""
    system, user = prompt_yukle(ad)
    return doldur(system, **degerler), doldur(user, **degerler)
