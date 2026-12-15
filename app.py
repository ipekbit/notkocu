"""
NotKoçu: Ders notlarından sınav hazırlık asistanı.
Çalıştırma:  streamlit run app.py
"""

import json
import os

import streamlit as st
from dotenv import load_dotenv
from pypdf import PdfReader

from core.llm import istemci_olustur, MODELLER, VARSAYILAN_MODEL
from core.gorevler import (ozet_uret, quiz_uret, quiz_zinciri, soru_cevapla, notlari_kisalt,
                           VERSIYONLAR, VERSIYON_ACIKLAMALARI)
from core.dogrulama import quiz_degerlendir, ozet_degerlendir
from core.rag import NotIndeksi, kaynak_atiflari

st.set_page_config(page_title="NotKoçu", page_icon="📚", layout="wide")

# API anahtarını .env dosyasından (yerel) ya da st.secrets'tan (Streamlit Cloud) oku.
# Böylece anahtarı her seferinde elle girmek gerekmez.
load_dotenv()


def kayitli_anahtar() -> str:
    try:
        if "GROQ_API_KEY" in st.secrets:
            return st.secrets["GROQ_API_KEY"]
    except Exception:  # secrets.toml yoksa Streamlit hata verir
        pass
    return os.environ.get("GROQ_API_KEY", "")


# ── Oturum durumu ──────────────────────────────────────────────────────────
for anahtar, varsayilan in {"notlar": "", "indeks": None, "ozet": None,
                            "quiz": None, "quiz_cevaplar": {}, "sohbet": []}.items():
    st.session_state.setdefault(anahtar, varsayilan)


# ── Yan menü: ayarlar ──────────────────────────────────────────────────────
with st.sidebar:
    st.header("⚙️ Ayarlar")
    api_key = st.text_input(
        "Groq API Key", type="password",
        value=kayitli_anahtar(),
        help="console.groq.com adresinden ücretsiz alınır. .env dosyasına yazarsanız "
             "her seferinde girmeniz gerekmez.",
    )
    model = st.selectbox("Model", MODELLER, index=MODELLER.index(VARSAYILAN_MODEL))
    versiyon = st.radio("Prompt versiyonu", VERSIYONLAR, index=3, horizontal=True)
    st.caption(VERSIYON_ACIKLAMALARI[versiyon])
    temperature = st.slider("Temperature", 0.0, 1.0, 0.3, 0.1,
                            help="Düşük değer: tutarlı, tekrarlanabilir çıktı")
    st.divider()
    st.caption("Prompt dosyaları: `prompts/` klasörü. "
               "Versiyonları karşılaştırmak için **Prompt Laboratuvarı** sekmesini kullanın.")


def istemci_al():
    if not api_key:
        st.error("Önce sol menüden Groq API anahtarınızı girin.")
        st.stop()
    return istemci_olustur(api_key)


def metrik_goster(sonuc):
    """Bir görevin token/süre bilgisini ve kullanılan promptları gösterir."""
    c1, c2, c3 = st.columns(3)
    c1.metric("LLM çağrısı", len(sonuc.adimlar))
    c2.metric("Toplam token", sonuc.toplam_token)
    c3.metric("Süre (sn)", sonuc.toplam_sure)
    with st.expander("🔍 Kullanılan promptlar ve ham çıktılar"):
        for adim in sonuc.adimlar:
            st.markdown(f"**{adim['adim']}**  ·  {adim['input_token']} in / "
                        f"{adim['output_token']} out token · {adim['sure_sn']} sn")
            if adim["system"]:
                st.text_area("System", adim["system"], height=150, disabled=True,
                             key=f"s_{id(sonuc)}_{adim['adim']}")
            st.text_area("User", adim["user"][:3000], height=120, disabled=True,
                         key=f"u_{id(sonuc)}_{adim['adim']}")
            st.code(adim["cikti"][:4000], language="json")


st.title("📚 NotKoçu")
st.caption("Ders notlarını yükle; özet çıkar, kendini quiz ile test et, notlarına soru sor.")

sekme_not, sekme_ozet, sekme_quiz, sekme_sor, sekme_lab = st.tabs(
    ["📄 Notlar", "📝 Özet", "❓ Quiz", "💬 Notlara Sor", "🔬 Prompt Laboratuvarı"])

# ── 1) Not yükleme ─────────────────────────────────────────────────────────
with sekme_not:
    dosya = st.file_uploader("PDF veya TXT ders notu yükle", type=["pdf", "txt", "md"])
    yapistirilan = st.text_area("...ya da notlarını buraya yapıştır", height=250)

    if st.button("Notları kullan", type="primary"):
        metin = ""
        if dosya is not None:
            if dosya.name.lower().endswith(".pdf"):
                okuyucu = PdfReader(dosya)
                metin = "\n".join((sayfa.extract_text() or "") for sayfa in okuyucu.pages)
            else:
                metin = dosya.read().decode("utf-8", errors="ignore")
        metin = metin or yapistirilan
        if len(metin.split()) < 30:
            st.warning("Not çok kısa (30 kelimeden az). Daha uzun bir metin yükleyin.")
        else:
            metin, kesildi = notlari_kisalt(metin)
            if kesildi:
                st.warning("Notlar çok uzun olduğu için ilk 15.000 karakter kullanılacak.")
            st.session_state.update(notlar=metin, indeks=NotIndeksi(metin),
                                    ozet=None, quiz=None, quiz_cevaplar={}, sohbet=[])
            st.success(f"Notlar hazır: {len(metin.split())} kelime, "
                       f"{len(st.session_state.indeks.parcalar)} parçaya bölündü.")

    if st.session_state.notlar:
        with st.expander("Yüklü notları göster"):
            st.write(st.session_state.notlar)

notlar = st.session_state.notlar

# ── 2) Özet ────────────────────────────────────────────────────────────────
with sekme_ozet:
    if not notlar:
        st.info("Önce **Notlar** sekmesinden not yükleyin.")
    else:
        if st.button("Özet çıkar", type="primary"):
            with st.spinner("Özet hazırlanıyor..."):
                st.session_state.ozet = ozet_uret(istemci_al(), notlar, versiyon, model, temperature)
        if st.session_state.ozet:
            sonuc = st.session_state.ozet
            st.markdown(sonuc.cikti)
            st.download_button("Özeti indir (.md)", sonuc.cikti, "ozet.md")
            st.json(ozet_degerlendir(sonuc.cikti, notlar), expanded=False)
            metrik_goster(sonuc)

# ── 3) Quiz ────────────────────────────────────────────────────────────────
with sekme_quiz:
    if not notlar:
        st.info("Önce **Notlar** sekmesinden not yükleyin.")
    else:
        c1, c2 = st.columns(2)
        soru_sayisi = c1.number_input("Soru sayısı", 3, 15, 5)
        yontem = c2.radio("Yöntem", ["Tek adım (seçili versiyon)", "Prompt zinciri (3 adım)"])

        if st.button("Quiz oluştur", type="primary"):
            with st.spinner("Sorular hazırlanıyor..."):
                istemci = istemci_al()
                if yontem.startswith("Tek"):
                    st.session_state.quiz = quiz_uret(istemci, notlar, soru_sayisi, versiyon,
                                                      model, temperature)
                else:
                    st.session_state.quiz = quiz_zinciri(istemci, notlar, soru_sayisi,
                                                         model, temperature)
                st.session_state.quiz_cevaplar = {}

        sonuc = st.session_state.quiz
        if sonuc:
            rapor = quiz_degerlendir(sonuc.veri, notlar, soru_sayisi)
            if sonuc.veri is None:
                st.warning("Model yapılandırılmış (JSON) çıktı üretmedi; ham çıktı aşağıda. "
                           "v1 promptunun beklenen sınırlaması budur, v2 veya v3'ü deneyin.")
                st.markdown(sonuc.cikti)
            else:
                if sonuc.veri.get("uyari"):
                    st.info(f"Model notu: {sonuc.veri['uyari']}")
                sorular = sonuc.veri.get("sorular", [])
                with st.form("quiz_formu"):
                    for i, s in enumerate(sorular):
                        st.markdown(f"**{i + 1}. {s.get('soru', '')}**  "
                                    f"`{s.get('zorluk', '?')}` `{s.get('bilissel_duzey', '?')}`")
                        secenekler = s.get("secenekler", {}) or {}
                        st.radio("Cevabın", list(secenekler.keys()), index=None, key=f"q{i}",
                                 format_func=lambda h, sec=secenekler: f"{h}) {sec.get(h, '')}",
                                 label_visibility="collapsed")
                    gonder = st.form_submit_button("Cevapları kontrol et")

                if gonder:
                    dogru = 0
                    for i, s in enumerate(sorular):
                        verilen = st.session_state.get(f"q{i}")
                        if verilen == s.get("dogru_cevap"):
                            dogru += 1
                            st.success(f"{i + 1}. Doğru ({verilen})")
                        else:
                            st.error(f"{i + 1}. Yanlış. Senin cevabın: {verilen or '-'}, "
                                     f"doğru cevap: {s.get('dogru_cevap')}")
                        st.caption(f"💡 {s.get('aciklama', '')}")
                        st.caption(f"📌 Notlardan: “{s.get('kaynak_alinti', '')}”")
                    st.subheader(f"Puan: {dogru} / {len(sorular)}")

                st.download_button("Quiz'i indir (.json)",
                                   json.dumps(sonuc.veri, ensure_ascii=False, indent=2),
                                   "quiz.json")

            with st.expander("✅ Otomatik kalite kontrolü"):
                st.json(rapor)
            metrik_goster(sonuc)

# ── 4) Notlara soru sor (RAG) ──────────────────────────────────────────────
with sekme_sor:
    if not notlar:
        st.info("Önce **Notlar** sekmesinden not yükleyin.")
    else:
        rag_acik = st.toggle("RAG açık (yalnızca notlardan cevapla)", value=True,
                             help="Kapatırsanız model notları görmeden genel bilgisiyle cevaplar. "
                                  "Farkı görmek için iki durumu karşılaştırın.")
        for mesaj in st.session_state.sohbet:
            with st.chat_message(mesaj["rol"]):
                st.markdown(mesaj["metin"])

        soru = st.chat_input("Notlarınla ilgili bir soru sor...")
        if soru:
            st.session_state.sohbet.append({"rol": "user", "metin": soru})
            with st.chat_message("user"):
                st.markdown(soru)
            with st.chat_message("assistant"):
                with st.spinner("Notlarda aranıyor..."):
                    sonuc, bulunanlar = soru_cevapla(istemci_al(), st.session_state.indeks,
                                                     soru, rag=rag_acik, model=model)
                st.markdown(sonuc.cikti)
                if bulunanlar:
                    with st.expander("Kullanılan not parçaları"):
                        atiflar = kaynak_atiflari(sonuc.cikti)
                        for no, metin, skor in bulunanlar:
                            isaret = "✅" if no in atiflar else "▫️"
                            st.markdown(f"{isaret} **Parça {no}** (benzerlik {skor})")
                            st.caption(metin)
            st.session_state.sohbet.append({"rol": "assistant", "metin": sonuc.cikti})

# ── 5) Prompt laboratuvarı: aynı girdi, iki versiyon yan yana ───────────────
with sekme_lab:
    st.markdown("Aynı notları iki farklı prompt versiyonuyla çalıştırıp sonuçları yan yana karşılaştırın.")
    if not notlar:
        st.info("Önce **Notlar** sekmesinden not yükleyin.")
    else:
        c1, c2, c3 = st.columns(3)
        gorev = c1.selectbox("Görev", ["Quiz", "Özet"])
        sol_v = c2.selectbox("Sol", VERSIYONLAR + (["zincir"] if gorev == "Quiz" else []), index=0)
        sag_v = c3.selectbox("Sağ", VERSIYONLAR + (["zincir"] if gorev == "Quiz" else []), index=3)

        if st.button("Karşılaştır", type="primary"):
            istemci = istemci_al()
            for kolon, v in zip(st.columns(2), [sol_v, sag_v]):
                with kolon:
                    st.subheader(v)
                    with st.spinner(f"{v} çalışıyor..."):
                        if gorev == "Özet":
                            s = ozet_uret(istemci, notlar, v, model, temperature)
                            st.json(ozet_degerlendir(s.cikti, notlar))
                            st.markdown(s.cikti)
                        else:
                            s = (quiz_zinciri(istemci, notlar, 5, model, temperature) if v == "zincir"
                                 else quiz_uret(istemci, notlar, 5, v, model, temperature))
                            st.json(quiz_degerlendir(s.veri, notlar, 5))
                            if s.veri:
                                st.json(s.veri, expanded=False)
                            else:
                                st.markdown(s.cikti)
                    metrik_goster(s)
