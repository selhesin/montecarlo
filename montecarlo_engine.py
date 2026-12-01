import io
import zipfile
import xml.etree.ElementTree as ET
import numpy as np
import pandas as pd


def parse_edefter_summary(uploaded_files) -> dict:
    """Yüklenen e-Defter XML/ZIP dosyalarından hesap bakiyeleri ve aylık nakit/gider ortalamaları çıkarır."""
    rows = []

    for up_file in uploaded_files or []:
        fname = up_file.name
        raw = up_file.getvalue()
        blobs = []

        if fname.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                for name in zf.namelist():
                    if name.lower().endswith(".xml"):
                        blobs.append(zf.read(name))
        elif fname.lower().endswith(".xml"):
            blobs.append(raw)

        for content in blobs:
            root = ET.fromstring(content)
            for entry in root.iter():
                if entry.tag.endswith("entryHeader"):
                    entry_date = ""
                    for child in entry:
                        if child.tag.split("}")[-1] == "enteredDate":
                            entry_date = (child.text or "").strip()

                    for detail in entry:
                        if detail.tag.endswith("entryDetail"):
                            acc_code = ""
                            dc = ""
                            amt = 0.0
                            for d_child in detail:
                                d_tag = d_child.tag.split("}")[-1]
                                if d_tag == "account":
                                    for a_child in d_child:
                                        if a_child.tag.split("}")[-1] == "accountMainID":
                                            acc_code = (a_child.text or "").strip()
                                elif d_tag == "debitCreditCode":
                                    dc = (d_child.text or "").strip().upper()
                                elif d_tag == "amount":
                                    try:
                                        amt = float((d_child.text or "0").replace(",", ".").strip())
                                    except ValueError:
                                        amt = 0.0

                            if amt > 0 and acc_code:
                                ana = acc_code[:3] if len(acc_code) >= 3 else acc_code
                                ay = entry_date[:7] if len(entry_date) >= 7 else "Bilinmeyen"
                                rows.append({
                                    "Ay": ay,
                                    "Ana_Hesap": ana,
                                    "Borc": amt if dc in ("D", "B") else 0.0,
                                    "Alacak": amt if dc in ("C", "A") else 0.0,
                                })

    if not rows:
        return {
            "found": False,
            "acilis_nakit": 500_000.0,
            "aylik_tahsilat": 1_200_000.0,
            "aylik_odeme": 750_000.0,
            "aylik_sabit_gider": 250_000.0,
            "cari_oran": 1.45,
            "likidite_orani": 1.05,
            "borc_ozkaynak": 1.60,
        }

    df = pd.DataFrame(rows)

    def net_bakiye(hesap_list, aktif=True):
        sub = df[df["Ana_Hesap"].isin(hesap_list)]
        b = sub["Borc"].sum()
        a = sub["Alacak"].sum()
        return float((b - a) if aktif else (a - b))

    kasa_banka = net_bakiye(["100", "101", "102", "108"], aktif=True)
    alacaklar = net_bakiye(["120", "121", "126", "127", "131", "136"], aktif=True)
    stoklar = net_bakiye(["150", "151", "152", "153", "157"], aktif=True)
    diger_donen = net_bakiye(["180", "190", "191", "193", "195", "196", "197", "198"], aktif=True)
    kv_borc = net_bakiye(["300", "303", "309", "320", "321", "329", "331", "335", "336", "360", "361", "370", "372", "380"], aktif=False)
    ozkaynak = net_bakiye(["500", "502", "540", "542", "570", "590"], aktif=False) - max(0.0, net_bakiye(["580", "591"], aktif=True))

    donen_varlik = max(0.0, kasa_banka + alacaklar + stoklar + diger_donen)
    likit_varlik = max(0.0, kasa_banka + alacaklar)

    ay_sayisi = max(1, df[df["Ay"] != "Bilinmeyen"]["Ay"].nunique())

    # Nakit giriş/çıkış ve gider tahminleri
    banka_giris_aylik = float(df[df["Ana_Hesap"].isin(["100", "102"])]["Borc"].sum() / ay_sayisi)
    banka_cikis_aylik = float(df[df["Ana_Hesap"].isin(["100", "102"])]["Alacak"].sum() / ay_sayisi)
    gider_aylik = float(df[df["Ana_Hesap"].str.startswith(("74", "76", "77", "78"))]["Borc"].sum() / ay_sayisi)

    sabit_gider_tahmini = round(gider_aylik * 0.6, 2) if gider_aylik > 0 else 250_000.0
    ticari_odeme_tahmini = max(0.0, round(banka_cikis_aylik - sabit_gider_tahmini, 2)) if banka_cikis_aylik > 0 else 750_000.0
    tahsilat_tahmini = round(banka_giris_aylik, 2) if banka_giris_aylik > 0 else 1_200_000.0

    cari_oran = round(donen_varlik / kv_borc, 2) if kv_borc > 0 else 0.0
    likidite_orani = round(likit_varlik / kv_borc, 2) if kv_borc > 0 else 0.0
    borc_ozkaynak = round(kv_borc / ozkaynak, 2) if ozkaynak > 0 else 0.0

    return {
        "found": True,
        "acilis_nakit": round(max(0.0, kasa_banka), 2),
        "aylik_tahsilat": tahsilat_tahmini,
        "aylik_odeme": ticari_odeme_tahmini,
        "aylik_sabit_gider": sabit_gider_tahmini,
        "cari_oran": cari_oran,
        "likidite_orani": likidite_orani,
        "borc_ozkaynak": borc_ozkaynak,
    }


def hesapla_kredi_taksiti(kredi_tutari: float, vade_ay: int, aylik_faiz_bsmv_pct: float) -> float:
    """Sabit taksitli (annuite) aylık kredi taksitini hesaplar."""
    if kredi_tutari <= 0 or vade_ay <= 0:
        return 0.0
    r = aylik_faiz_bsmv_pct / 100.0
    if r == 0:
        return kredi_tutari / vade_ay
    return kredi_tutari * (r * ((1 + r) ** vade_ay)) / (((1 + r) ** vade_ay) - 1)


def run_monte_carlo(
    acilis_nakit: float,
    aylik_tahsilat: float,
    aylik_odeme: float,
    aylik_sabit_gider: float,
    aylik_taksit: float,
    taksit_baslangic_ay: int,
    taksit_bitis_ay: int,
    tahsilat_oynaklik_pct: float,
    odeme_oynaklik_pct: float,
    sabit_gider_oynaklik_pct: float,
    asgari_nakit_siniri: float,
    ay_sayisi: int = 12,
    n_senaryo: int = 5000,
    seed: int = 42,
) -> tuple[np.ndarray, pd.DataFrame, dict]:
    """Monte Carlo nakit akışı ve kredi taksiti ödeme gücü simülasyonu çalıştırır."""
    rng = np.random.default_rng(seed)

    # Boyut: (n_senaryo, ay_sayisi)
    tahsilat_carpan = np.clip(
        rng.normal(loc=1.0, scale=tahsilat_oynaklik_pct / 100.0, size=(n_senaryo, ay_sayisi)),
        0.1,
        3.0,
    )
    odeme_carpan = np.clip(
        rng.normal(loc=1.0, scale=odeme_oynaklik_pct / 100.0, size=(n_senaryo, ay_sayisi)),
        0.1,
        3.0,
    )
    sabit_carpan = np.clip(
        rng.normal(loc=1.0, scale=sabit_gider_oynaklik_pct / 100.0, size=(n_senaryo, ay_sayisi)),
        0.5,
        2.0,
    )

    tahsilat_mat = aylik_tahsilat * tahsilat_carpan
    odeme_mat = aylik_odeme * odeme_carpan
    sabit_mat = aylik_sabit_gider * sabit_carpan

    taksit_vektor = np.zeros(ay_sayisi, dtype=float)
    for m in range(1, ay_sayisi + 1):
        if taksit_baslangic_ay <= m <= taksit_bitis_ay:
            taksit_vektor[m - 1] = aylik_taksit

    net_akis_mat = tahsilat_mat - odeme_mat - sabit_mat - taksit_vektor[None, :]

    nakit_mat = np.zeros((n_senaryo, ay_sayisi + 1), dtype=float)
    nakit_mat[:, 0] = acilis_nakit
    for m in range(ay_sayisi):
        nakit_mat[:, m + 1] = nakit_mat[:, m] + net_akis_mat[:, m]

    donem_nakit = nakit_mat[:, 1:]  # Ay 1 .. Ay N

    # Her senaryonun ufuk boyunca minimum nakdi
    min_nakit_senaryo = donem_nakit.min(axis=1)
    son_nakit_senaryo = donem_nakit[:, -1]

    eksi_nakit_olasiligi = float((min_nakit_senaryo < 0).mean() * 100.0)
    sinir_alti_olasiligi = float((min_nakit_senaryo < asgari_nakit_siniri).mean() * 100.0)
    kredi_odeme_basari_olasiligi = float((min_nakit_senaryo >= asgari_nakit_siniri).mean() * 100.0)

    # Aylık özet tablo
    ay_rows = []
    for m in range(ay_sayisi):
        col = donem_nakit[:, m]
        ay_rows.append({
            "Ay": f"Ay {m + 1}",
            "Ortalama_Nakit": round(float(col.mean()), 2),
            "Medyan_P50": round(float(np.percentile(col, 50)), 2),
            "Kotumser_P10": round(float(np.percentile(col, 10)), 2),
            "Iyimser_P90": round(float(np.percentile(col, 90)), 2),
            "Negatif_Nakit_Risk_%": round(float((col < 0).mean() * 100.0), 2),
            "Sinir_Alti_Risk_%": round(float((col < asgari_nakit_siniri).mean() * 100.0), 2),
        })

    ozet_df = pd.DataFrame(ay_rows)

    metrikler = {
        "Senaryo_Sayisi": n_senaryo,
        "Aylik_Taksit": round(float(aylik_taksit), 2),
        "Kredi_Odeme_Guven_Skoru_%": round(kredi_odeme_basari_olasiligi, 2),
        "Eksi_Nakde_Dusme_Olasiligi_%": round(eksi_nakit_olasiligi, 2),
        "Asgari_Sinir_Alti_Olasiligi_%": round(sinir_alti_olasiligi, 2),
        "Son_Ay_Medyan_Nakit": round(float(np.percentile(son_nakit_senaryo, 50)), 2),
        "Son_Ay_P10_Kotumser": round(float(np.percentile(son_nakit_senaryo, 10)), 2),
        "En_Kotü_P5_Minimum_Nakit": round(float(np.percentile(min_nakit_senaryo, 5)), 2),
    }

    return donem_nakit, ozet_df, metrikler


def build_excel_report(metrikler: dict, ozet_df: pd.DataFrame, rasyo_df: pd.DataFrame) -> bytes:
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        pd.DataFrame([metrikler]).to_excel(writer, sheet_name="Simulasyon_Ozet", index=False)
        rasyo_df.to_excel(writer, sheet_name="Finansal_Rasyolar", index=False)
        ozet_df.to_excel(writer, sheet_name="Aylik_Nakit_Bantlari", index=False)
    out.seek(0)
    return out.getvalue()
