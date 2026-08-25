from fastapi import FastAPI
from catboost import CatBoostRegressor
import pandas as pd
import numpy as np
from datetime import timedelta
import os
import unicodedata

app = FastAPI(title="Hava Kalitesi Mega API")

# Bu dosyanın bulunduğu klasör (HavaKalitesi_API/)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EXCEL_DIR = BASE_DIR          # Excel dosyaları main.py ile aynı klasörde
MODEL_DIR = os.path.join(BASE_DIR, "Modeller")

# İstasyon adı normalize: türkçe karakter + küçük harf
def normalize_station_name(name: str) -> str:
    name = name.strip()
    replacements = {
        'ü': 'u', 'ö': 'o', 'ş': 's', 'ğ': 'g', 'ı': 'i', 'ç': 'c',
        'Ü': 'U', 'Ö': 'O', 'Ş': 'S', 'Ğ': 'G', 'İ': 'I', 'Ç': 'C',
    }
    for k, v in replacements.items():
        name = name.replace(k, v)
    return name.lower()

ISTASYON_BILGILERI = {
    "hurriyet": {"excel": "Dolu - Kopya.xlsx",   "model_ek": "Dolu"},
    "kocasinan": {"excel": "DoluK - Kopya.xlsx", "model_ek": "DoluK"},
    "melikgazi": {"excel": "DoluM - Kopya.xlsx", "model_ek": "DoluM"},
    "osb":       {"excel": "DoluO - Kopya.xlsx", "model_ek": "DoluO"},
    "talas":     {"excel": "DoluT - Kopya.xlsx", "model_ek": "DoluT"},
    "trafik":    {"excel": "DoluTR - Kopya.xlsx","model_ek": "DoluTR"},
    # Eski alias'lar (geriye dönük uyumluluk)
    "dolu":      {"excel": "Dolu - Kopya.xlsx",  "model_ek": "Dolu"},
}

# =====================================================================
# --- GÜNCEL ÖZELLİK MÜHENDİSLİĞİ (MEGA KOD İLE %100 AYNI) ---
# =====================================================================
def add_features_advanced(data, target_col, mevcut_gazlar):
    d = data.copy()
    
    d['hour']       = d['Tarih'].dt.hour
    d['dayofweek']  = d['Tarih'].dt.dayofweek
    d['month']      = d['Tarih'].dt.month
    d['dayofyear']  = d['Tarih'].dt.dayofyear
    d['is_weekend'] = d['dayofweek'].isin([5, 6]).astype(int)
    d['hour_sin']   = np.sin(2 * np.pi * d['hour'] / 24)
    d['hour_cos']   = np.cos(2 * np.pi * d['hour'] / 24)
    d['month_sin']  = np.sin(2 * np.pi * d['month'] / 12)
    d['month_cos']  = np.cos(2 * np.pi * d['month'] / 12)

    # Hedef değişken için lag özellikleri
    for lag in [1, 2, 3, 6, 12, 24, 48, 168]:
        d[f'{target_col}_lag{lag}'] = d[target_col].shift(lag)

    # Diğer gaz değişkenleri için lag özellikleri
    other_cols = [c for c in mevcut_gazlar if c != target_col]
    for col in other_cols:
        if col in d.columns:
            d[f'{col}_lag1'] = d[col].shift(1)
            d[f'{col}_lag3'] = d[col].shift(3)
            d[f'{col}_lag6'] = d[col].shift(6)

    # Rolling istatistikler (hedef değişken için)
    shifted = d[target_col].shift(1)
    for w in [3, 6, 12, 24, 48, 168]:
        d[f'roll_mean{w}'] = shifted.rolling(w).mean()
        d[f'roll_std{w}']  = shifted.rolling(w).std()
        d[f'roll_max{w}']  = shifted.rolling(w).max()
        d[f'roll_min{w}']  = shifted.rolling(w).min()

    d[f'{target_col}_diff1']  = d[target_col].shift(1).diff(1)
    d[f'{target_col}_diff24'] = d[target_col].shift(1).diff(24)

    return d.dropna().reset_index(drop=True)
# =====================================================================

@app.get("/istasyon_ozeti/{istasyon_adi}")
def istasyon_ozeti(istasyon_adi: str):
    key = normalize_station_name(istasyon_adi)
    bilgi = ISTASYON_BILGILERI.get(key)

    if not bilgi:
        return {"hata": f"Tanımsız istasyon: '{istasyon_adi}' (normalize: '{key}'). "
                        f"Geçerli isimler: {list(ISTASYON_BILGILERI.keys())}"}

    excel_yolu = os.path.join(EXCEL_DIR, bilgi["excel"])
    if not os.path.exists(excel_yolu):
        return {"hata": f"Excel bulunamadı: {excel_yolu}"}

    df_raw = pd.read_excel(excel_yolu, engine="openpyxl")
    df_raw.columns = [str(col).split(' ')[0].strip() for col in df_raw.columns]
    
    # Tarih sütununu güvene al
    if 'Tarih' not in df_raw.columns:
        df_raw.rename(columns={df_raw.columns[0]: 'Tarih'}, inplace=True)
        
    df_raw['Tarih'] = pd.to_datetime(df_raw['Tarih'])
    df_raw = df_raw.sort_values('Tarih').tail(300).reset_index(drop=True)

    mevcut_gazlar = [col for col in df_raw.columns if col != 'Tarih']
    
    # Sayısal formata çevir ve boşlukları doldur
    for col in mevcut_gazlar:
        df_raw[col] = pd.to_numeric(df_raw[col], errors='coerce')
    df_raw = df_raw.ffill().bfill()
    
    anlik_degerler = {gaz: round(float(df_raw[gaz].iloc[-1]), 2) for gaz in mevcut_gazlar}

    tum_tahminler = {}
    model_on_ek = bilgi["model_ek"]

    for gaz in mevcut_gazlar:
        model_yolu = os.path.join(MODEL_DIR, f"{model_on_ek}_{gaz}_model.cbm")
        if not os.path.exists(model_yolu):
            continue

        try:
            model = CatBoostRegressor()
            model.load_model(model_yolu)
            model_features = model.feature_names_

            temp_df = df_raw.copy()
            gaz_tahminleri = []

            for i in range(24):
                # Mega Kodun özelliklerini kullanarak veriyi hazırla
                df_hazir = add_features_advanced(temp_df, gaz, mevcut_gazlar)

                # Eğer modelin beklediği bir sütun o anki veride yoksa, 0 ile doldur (Çökmeyi engeller)
                for f in model_features:
                    if f not in df_hazir.columns:
                        df_hazir[f] = 0

                X_tahmin = df_hazir[model_features].iloc[[-1]]
                tahmin = float(max(0, model.predict(X_tahmin)[0]))

                tarih = temp_df['Tarih'].iloc[-1] + timedelta(hours=1)
                gaz_tahminleri.append({
                    "saat": tarih.strftime("%H:%M"),
                    "deger": round(tahmin, 1)
                })

                yeni_satir = {col: np.nan for col in temp_df.columns}
                yeni_satir['Tarih'] = tarih
                yeni_satir[gaz] = tahmin
                temp_df = pd.concat([temp_df, pd.DataFrame([yeni_satir])], ignore_index=True)
                temp_df = temp_df.ffill()

            tum_tahminler[gaz] = gaz_tahminleri

        except Exception as e:
            print(f"Model yükleme/tahmin hatası ({gaz}): {e}")
            continue

    return {
        "istasyon": istasyon_adi,
        "anlik_degerler": anlik_degerler,
        "tahminler": tum_tahminler
    }