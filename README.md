# 📚 NotKoçu: Ders Notlarından Sınav Hazırlık Asistanı

Prompt Engineering dersi dönem projesi.

NotKoçu, öğrencinin kendi ders notlarını (PDF/TXT ya da yapıştırılmış metin) alır ve büyük dil modeli (LLM) kullanarak:

1. **Sınav öncesi tekrar özeti** çıkarır,
2. **Çoktan seçmeli quiz** üretir, öğrenci arayüzde çözer, puanını, açıklamaları ve sorunun notlardaki kaynağını görür,
3. **Notlara soru sorma** imkânı verir (RAG): model yalnızca öğrencinin notlarına dayanarak cevap verir, notlarda olmayan bilgiyi uydurmaz,
4. **Prompt Laboratuvarı** ile aynı notları farklı prompt versiyonlarıyla yan yana çalıştırıp karşılaştırır.

## Problem

Öğrenciler sınava hazırlanırken notlarını tekrar tekrar okur ama kendilerini test edecek soru bulamazlar. Genel amaçlı sohbet botları ise (1) sorularda notlarda olmayan bilgiler uydurabilir, (2) dersin kapsamı dışına çıkabilir, (3) çıktıyı her seferinde farklı biçimde verir. NotKoçu, soruları **yalnızca öğrencinin notlarına dayandıran**, her sorunun kaynağını gösteren ve çıktısı otomatik doğrulanan bir çalışma asistanıdır.

## Kullanılan Prompt Engineering teknikleri

| Teknik | Nerede |
|---|
| System prompt tasarımı | Tüm v2/v3 promptları, ders şablonu: ROL / GÖREV / BAĞLAM / KISITLAR / ÇIKTI FORMATI / ÖRNEKLER / BAŞARI KRİTERİ |
| Zero-shot | `quiz_v1`, `ozet_v1`, `quiz_v2` |
| Role prompting | Öğretim asistanı, ölçme-değerlendirme uzmanı, denetleyici editör rolleri |
| Few-shot (karşıt örnekli) | `quiz_v3`, `quiz_v4`: bir iyi ve bir kötü soru örneği |
| Structured Output | `quiz_v2`: JSON modu, `quiz_v3`/`v4`: strict JSON Schema (`core/dogrulama.py` → `QUIZ_SEMASI`) |
| Prompt optimizasyonu | v1 → v4: her versiyon bir önceki testin sonuçlarına göre düzeltildi (`prompts/README.md`) |
| Prompt Chaining | Quiz zinciri: kavram çıkar → soru üret → denetle/düzelt (`zincir_*.md`) |
| RAG | Notlar parçalara bölünür, TF-IDF ile en ilgili parçalar bulunur, sadece onlarla cevap verilir (`core/rag.py`) |
| Doğrulama ve injection koruması | Notlar `<notlar>` etiketinde veri olarak işaretlenir; çıktı Python'da şema ve kaynak kontrolünden geçer |

Ayrıntılı versiyon geçmişi: [`prompts/README.md`](prompts/README.md). Proje raporu: [`docs/RAPOR.md`](docs/RAPOR.md).

## Öne çıkan sonuçlar

Testler 6 senaryoda (4 farklı ders, çok kısa bir not ve içine gizli talimat yerleştirilmiş bir not) `openai/gpt-oss-120b` ile yapıldı. Ayrıntılar: [`docs/RAPOR.md`](docs/RAPOR.md) ve [`evaluation/sonuclar/`](evaluation/sonuclar/openai_gpt-oss-120b/ozet_tablo.md).

| | v1 | v2 | v3 | v4 | Zincir |
|---|---|---|---|---|---|
| Quiz: JSON geçerli | 0/6 | 6/6 | 4/6 | 6/6 | 6/6 |
| Quiz: şema uyumu | %0 | %87 | %67 | %97 | %100 |
| Quiz: aynı alıntıya dayanan soru | 0 | 7 | 0 | 0 | 1 |

- **Notlara Sor:** RAG olmadan model notlarda olmayan 6 sorunun 6'sında cevap uydurdu; RAG ile 6'sında da "Bu bilgi notlarında yer almıyor." dedi.
- **Kısa not:** 3 cümlelik nottan 10 soru istendiğinde v2 10 soru uydurdu, v4 3 soru üretip uyarı verdi.
- **Özet:** v4'teki somut kelime sınırıyla özetler notun ~%60'ına indi (v3'te nottan uzundu).

## Model

**Groq API** üzerinden **`openai/gpt-oss-120b`** (derste kullanılan Groq altyapısı, ücretsiz katman). Llama 3.x modelleri Groq ücretsiz katmanında Ağustos 2026'da kapatıldığı için Groq'un önerdiği yerine geçen model seçildi. Bu model strict JSON Schema'yı da destekliyor. Karşılaştırma için `openai/gpt-oss-20b` ve `qwen/qwen3.8-27b` de arayüzden seçilebilir.

## Kurulum

```bash
git clone https://github.com/ipekbit/notkocu.git
cd notkocu
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

API anahtarını [console.groq.com](https://console.groq.com) adresinden ücretsiz alın. Proje klasöründe `.env` adlı bir dosya oluşturup içine şunu yazın (`.env.example` dosyasını örnek alabilirsiniz):

```
GROQ_API_KEY=gsk_...
```

Uygulama ve test scripti anahtarı bu dosyadan otomatik okur. İsterseniz anahtarı uygulamanın sol menüsüne de yapıştırabilirsiniz.

> ⚠️ API anahtarını asla koda yazmayın ve repoya eklemeyin. `.env` dosyası `.gitignore` içinde olduğu için GitHub'a yüklenmez.

## Çalıştırma

```bash
streamlit run app.py
```

Tarayıcıda `http://localhost:8501` açılır. Denemek için `evaluation/senaryolar/` klasöründeki örnek notları kullanabilirsiniz.

## Testler

API anahtarı gerektirmeyen birim testleri (doğrulama, prompt dosyaları, RAG):

```bash
pytest -q
```

Prompt versiyonlarının karşılaştırmalı değerlendirmesi (6 senaryo × özet/quiz/RAG):

```bash
python -m evaluation.degerlendir                  # tüm testler
python -m evaluation.degerlendir --gorev quiz     # sadece quiz
python -m evaluation.degerlendir --sadece-rapor   # API çağırmadan tabloyu yeniden üret
```

Sonuçlar `evaluation/sonuclar/<model>/ozet_tablo.md` ve `tum_sonuclar.csv` dosyalarına, ham model çıktıları `evaluation/sonuclar/ham/` klasörüne yazılır. Ücretsiz katmanın limitine takılırsanız aynı komutu daha sonra tekrar çalıştırın; tamamlanmış testler atlanır.

## Proje yapısı

```
app.py                     Streamlit web arayüzü
core/
  llm.py                   Groq API çağrısı, retry/backoff, token ve süre ölçümü
  prompts.py               prompts/ klasöründen prompt yükleme ve doldurma
  gorevler.py              Özet, quiz, prompt zinciri, RAG soru-cevap
  dogrulama.py             JSON ayrıştırma, şema, kaynak örtüşme ve kalite metrikleri
  rag.py                   Chunking + TF-IDF retrieval
prompts/                   Tüm promptlar (v1, v2, v3, zincir, RAG) + versiyon geçmişi
evaluation/
  senaryolar/              6 test notu (4 farklı ders + kısa not + prompt injection)
  senaryolar.json          Test senaryoları ve RAG soruları
  degerlendir.py           Karşılaştırmalı değerlendirme scripti
  sonuclar/                Test sonuçları
tests/                     Çevrimdışı birim testleri
docs/RAPOR.md              Proje raporu
```

## Ekip

| Ad Soyad |
|---|
| İpek Selin Yıldız |
