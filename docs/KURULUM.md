# KURULUM (taslak — henüz tamamlanmadı)

> Durum: `kur.bat` henüz yazılmadı (NEXT_ACTIONS madde 9). Bu sayfa her oturumda güncellenecek.
> Aşağıdaki adımlar şu an sadece geliştirici testleri içindir ve **Windows PC'de denenmedi**.

## Şimdilik: testleri çalıştırmak
1. Python 3.11 veya üstü kur (python.org, kurulumda "Add python.exe to PATH" kutusunu işaretle).
2. Komut İstemi'ni (cmd) aç ve repo klasörüne geç:
   `cd /d D:\Asistan`
3. Bağımlılıkları kur:
   `py -m pip install -r requirements.txt`
4. Testleri çalıştır:
   `py -m pytest -q`

## Ayar dosyası
`config.ornek.yaml` dosyasını `config.yaml` adıyla kopyala. İzinli klasörleri buradan değiştirebilirsin.
Dosyayı Not Defteri ile düzenlerken **UTF-8** olarak kaydet (Türkçe karakterler için).
`sunucu_host` 127.0.0.1 dışında bir değer olursa asistan açılmaz (güvenlik kuralı).
