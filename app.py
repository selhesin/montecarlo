import pandas as pd
import streamlit as st
from montecarlo_engine import (
    build_excel_report,
    hesapla_kredi_taksiti,
    parse_edefter_summary,
    run_monte_carlo,
)

st.set_page_config(page_title="Kredi & Nakit Akışı Monte Carlo Simülatörü", layout="wide")
st.title("İşletme Kredisi & Nakit Akışı Monte Carlo Simülatörü")
st.caption("e-Defter'den temel bakiyeleri/akışları okur; defterde olmayan kredi koşullarını ve belirsizlik aralıklarını manuel girerek ödeme gücünü simüle eder.")

uploaded_files = st.file_uploader(
    "İsteğe Bağlı: e-Defter XML veya ZIP dosyalarını yükleyin",
    type=["xml", "zip"],
    accept_multiple_files=True,
)

edefter_data = parse_edefter_summary(uploaded_files)
if edefter_data["found"]:
    st.success("e-Defter verisi okundu; başlangıç değerleri otomatik dolduruldu (dilerseniz aşağıdan manuel değiştirebilirsiniz).")
else:
    st.info("e-Defter yüklenmedi; varsayılan / manuel değerlerle simülasyon çalıştırabilirsiniz.")

st.sidebar.header("1. Nakit & Akış Girdileri (Manuel Düzenlenebilir)")
acilis_nakit = st.sidebar.number_input("Açılış Nakdi (TL)", value=float(edefter_data["acilis_nakit"]), step=50_000.0)
aylik_tahsilat = st.sidebar.number_input("Aylık Beklenen Tahsilat (TL)", value=float(edefter_data["aylik_tahsilat"]), step=50_000.0)
aylik_odeme = st.sidebar.number_input("Aylık Ticari Ödemeler (TL)", value=float(edefter_data["aylik_odeme"]), step=50_000.0)
aylik_sabit_gider = st.sidebar.number_input("Aylık Sabit Giderler (TL)", value=float(edefter_data["aylik_sabit_gider"]), step=25_000.0)

st.sidebar.header("2. Kredi Bilgileri (Manuel)")
kredi_modu = st.sidebar.radio("Kredi Giriş Şekli", ["Tutar + Vade + Faiz/BSMV", "Doğrudan Aylık Taksit"])

if kredi_modu == "Tutar + Vade + Faiz/BSMV":
    kredi_tutari = st.sidebar.number_input("Kredi Tutarı (TL)", min_value=0.0, value=1_500_000.0, step=100_000.0)
    vade_ay = st.sidebar.number_input("Vade (Ay)", min_value=1, max_value=120, value=12, step=1)
    aylik_faiz_bsmv = st.sidebar.number_input("Aylık Faiz + BSMV Oranı (%)", min_value=0.0, max_value=25.0, value=4.5, step=0.1)
    aylik_taksit = hesapla_kredi_taksiti(kredi_tutari, int(vade_ay), aylik_faiz_bsmv)
else:
    aylik_taksit = st.sidebar.number_input("Aylık Kredi Taksiti (TL)", min_value=0.0, value=165_000.0, step=10_000.0)

taksit_bas = st.sidebar.number_input("İlk Taksit Ayı", min_value=1, max_value=36, value=1, step=1)
taksit_bitis = st.sidebar.number_input("Son Taksit Ayı", min_value=1, max_value=36, value=12, step=1)

st.sidebar.header("3. Belirsizlik & Simülasyon Ayarları")
ay_sayisi = st.sidebar.selectbox("Projeksiyon Süresi (Ay)", [6, 12, 18, 24], index=1)
tahsilat_oynaklik = st.sidebar.slider("Tahsilat Oynaklığı (±%)", 0, 60, 18, step=1)
odeme_oynaklik = st.sidebar.slider("Ticari Ödeme Oynaklığı (±%)", 0, 50, 12, step=1)
sabit_oynaklik = st.sidebar.slider("Sabit Gider Oynaklığı (±%)", 0, 30, 5, step=1)
asgari_sinir = st.sidebar.number_input("Asgari Emniyet Nakit Sınırı (TL)", value=100_000.0, step=25_000.0)
n_senaryo = st.sidebar.select_slider("Monte Carlo Senaryo Sayısı", options=[1000, 2500, 5000, 10000], value=5000)

st.subheader("Finansal Rasyolar (e-Defter / Manuel Referans)")
r1, r2, r3, r4 = st.columns(4)
r1.metric("Cari Oran", edefter_data["cari_oran"])
r2.metric("Likidite Oranı", edefter_data["likidite_orani"])
r3.metric("Borç / Özkaynak", edefter_data["borc_ozkaynak"])
r4.metric("Hesaplanan Aylık Taksit", f"{aylik_taksit:,.2f} TL".replace(",", "X").replace(".", ",").replace("X", "."))

donem_nakit, ozet_df, metrikler = run_monte_carlo(
    acilis_nakit=acilis_nakit,
    aylik_tahsilat=aylik_tahsilat,
    aylik_odeme=aylik_odeme,
    aylik_sabit_gider=aylik_sabit_gider,
    aylik_taksit=aylik_taksit,
    taksit_baslangic_ay=int(taksit_bas),
    taksit_bitis_ay=int(taksit_bitis),
    tahsilat_oynaklik_pct=float(tahsilat_oynaklik),
    odeme_oynaklik_pct=float(odeme_oynaklik),
    sabit_gider_oynaklik_pct=float(sabit_oynaklik),
    asgari_nakit_siniri=float(asgari_sinir),
    ay_sayisi=int(ay_sayisi),
    n_senaryo=int(n_senaryo),
)

st.subheader("Monte Carlo Kredi Ödeme Gücü ve Nakit Riski Özeti")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Emniyet Sınırı Üstünde Kalma", f"%{metrikler['Kredi_Odeme_Guven_Skoru_%']}")
m2.metric("Nakit Eksiye Düşme Olasılığı", f"%{metrikler['Eksi_Nakde_Dusme_Olasiligi_%']}")
m3.metric("Asgari Sınır Altı Olasılığı", f"%{metrikler['Asgari_Sinir_Alti_Olasiligi_%']}")
m4.metric("En Kötü %5 (P5) Min. Nakit", f"{metrikler['En_Kotü_P5_Minimum_Nakit']:,.0f} TL".replace(",", "X").replace(".", ",").replace("X", "."))

st.subheader("Aylık Nakit Senaryo Bantları (P10 Kötümser / Medyan / P90 İyimser)")
chart_df = ozet_df.set_index("Ay")[["Kotumser_P10", "Medyan_P50", "Iyimser_P90"]]
st.line_chart(chart_df, height=360)

st.subheader("Ay Bazlı Olasılık ve Nakit Tablosu")
st.dataframe(ozet_df, use_container_width=True, hide_index=True)

rasyo_df = pd.DataFrame([{
    "Cari_Oran": edefter_data["cari_oran"],
    "Likidite_Orani": edefter_data["likidite_orani"],
    "Borc_Ozkaynak": edefter_data["borc_ozkaynak"],
    "Hesaplanan_Aylik_Taksit": round(aylik_taksit, 2),
}])
excel_bytes = build_excel_report(metrikler, ozet_df, rasyo_df)

st.download_button(
    label="Simülasyon ve Rasyo Raporunu İndir (.xlsx)",
    data=excel_bytes,
    file_name="kredi_montecarlo_analiz.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)
