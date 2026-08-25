# Air Quality Prediction Backend

## Proje Özeti
FastAPI tabanlı servis, istasyon ölçüm verilerini CatBoostRegressor modelleriyle analiz ederek güncel değerleri ve 24 saatlik hava kalitesi tahminlerini sunar.

## FastAPI Mimarisi
`main.py`, Excel verilerini yükler, özellik mühendisliğini uygular, ilgili CatBoost modelini çalıştırır ve JSON yanıtı üretir.

## CatBoost Modelleri
`Modeller/` klasöründeki `.cbm` dosyaları istasyon ve gaz değişkeni bazında yüklenir. Model dosyaları repoda tutulur; büyük dosyalarda Git LFS değerlendirilmelidir.

## Desteklenen İstasyonlar
- Hürriyet
- Kocasinan
- Melikgazi
- OSB
- Talas
- Trafik

## Özellik Mühendisliği
Saat, haftanın günü, ay, yılın günü, hafta sonu, döngüsel zaman değişkenleri, lag değerleri ve rolling istatistikleri kullanılır.

## 24 Saatlik Çok Adımlı Tahmin
Her gaz için model çıktısı bir sonraki saate eklenir ve bu süreç 24 adım boyunca tekrarlanır.

## API Endpointleri
`GET /istasyon_ozeti/{istasyon_adi}`

## Kurulum
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Çalıştırma
```bash
uvicorn main:app --reload
```

## Örnek API isteği
```bash
curl http://127.0.0.1:8000/istasyon_ozeti/hurriyet
```

## Model Dosyaları
Excel veri dosyaları proje kökünde, CatBoost modelleri `Modeller/` klasöründedir. Kişisel veya gizli veri içeren dosyalar yayımlanmadan önce veri sahibinin izinleri ve anonimleştirme durumu doğrulanmalıdır.