# app.py
import io
import numpy as np
import pandas as pd
import streamlit as st

# --- Instellingen ---
REQUIRED_COLUMNS = ["Info 1", "Oppervlakte inkl. versnijding", "Gekoppeld"]

# Plaatformaten (mm) -> oppervlakte (m²)
PLATE_AREAS_M2 = {
    "3000x1500": (3000 * 1500) / 1_000_000,  # 4.50
    "2500x1250": (2500 * 1250) / 1_000_000,  # 3.125
    "2000x1000": (2000 * 1000) / 1_000_000,  # 2.00
}


def _to_numeric_series(s: pd.Series) -> pd.Series:
    """
    Maak waarden numeriek, ook als ze als tekst komen met komma-decimalen.
    Voorbeelden die dit aankan:
      - "12,34" -> 12.34
      - " 12.34 " -> 12.34
      - "" / None -> NaN
    """
    if pd.api.types.is_numeric_dtype(s):
        return s

    s_str = s.astype(str).str.strip()

    # Lege strings naar NaN
    s_str = s_str.replace({"": np.nan, "None": np.nan, "nan": np.nan, "NaN": np.nan})

    # Nederlandse komma-decimalen omzetten naar punt
    s_str = s_str.str.replace(",", ".", regex=False)

    return pd.to_numeric(s_str, errors="coerce")


def process_df(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = df.columns.str.strip()

    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Ontbrekende kolommen: {missing}\nGevonden: {list(df.columns)}")

    df_sel = df[REQUIRED_COLUMNS].copy()

    # ✅ Fix: als Info 1 in Excel maar 1x per blok staat
    df_sel["Info 1"] = df_sel["Info 1"].ffill().fillna("Onbekend")

    # Numeriek maken
    df_sel["Oppervlakte inkl. versnijding"] = _to_numeric_series(df_sel["Oppervlakte inkl. versnijding"])
    df_sel["Gekoppeld"] = _to_numeric_series(df_sel["Gekoppeld"])

    # Controle op NaN na conversie
    if df_sel["Oppervlakte inkl. versnijding"].isna().any() or df_sel["Gekoppeld"].isna().any():
        bad = df_sel[
            df_sel["Oppervlakte inkl. versnijding"].isna() | df_sel["Gekoppeld"].isna()
        ].head(15)
        raise ValueError(
            "Niet-numerieke/lege waarden gevonden in 'Oppervlakte inkl. versnijding' of 'Gekoppeld'.\n"
            f"Voorbeeld (max 15 rijen):\n{bad}"
        )

    # m² berekening
    df_sel["m2"] = (df_sel["Oppervlakte inkl. versnijding"] * df_sel["Gekoppeld"]) / 1_000_000

    # Groeperen per Info 1
    result = df_sel.groupby("Info 1", dropna=False, as_index=False)["m2"].sum()

    # Ronden op 2 decimalen
    result["m2"] = result["m2"].round(2)

    # Plaat-equivalenten (m² / plaatoppervlak), ook 2 decimalen
    result["3000x1500"] = (result["m2"] / PLATE_AREAS_M2["3000x1500"]).round(2)
    result["2500x1250"] = (result["m2"] / PLATE_AREAS_M2["2500x1250"]).round(2)
    result["2000x1000"] = (result["m2"] / PLATE_AREAS_M2["2000x1000"]).round(2)

    # Sortering: numeriek als het kan
    num = pd.to_numeric(result["Info 1"].astype(str), errors="coerce")
    result["_isnum"] = np.where(num.isna(), 1, 0)
    result["_num"] = num.fillna(0)
    result = result.sort_values(by=["_isnum", "_num", "Info 1"]).drop(columns=["_isnum", "_num"])

    # Kolomnamen voor output
    result = result.rename(columns={"Info 1": "Nummer", "m2": "Vierkante meters"})

    return result


def to_excel_bytes(df: pd.DataFrame) -> bytes:
    bio = io.BytesIO()
    with pd.ExcelWriter(bio, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Bysoft berekening")
    return bio.getvalue()


# --- Streamlit UI (minimal) ---
st.set_page_config(page_title="Bysoft berekening", layout="wide")
st.header("Bysoft berekening")

uploaded = st.file_uploader("Upload Excel", type=["xlsx", "xls"])

if uploaded:
    try:
        df = pd.read_excel(uploaded)
        result = process_df(df)

        st.dataframe(result, use_container_width=True)

        col1, col2 = st.columns(2)
        with col1:
            st.download_button(
                "Download CSV",
                data=result.to_csv(index=False).encode("utf-8-sig"),
                file_name="bysoft_berekening.csv",
                mime="text/csv",
            )
        with col2:
            st.download_button(
                "Download Excel",
                data=to_excel_bytes(result),
                file_name="bysoft_berekening.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

    except Exception as e:
        st.error("Fout bij verwerken van het bestand.")
        st.exception(e)
