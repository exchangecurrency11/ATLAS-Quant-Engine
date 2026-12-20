# BTC, ETH ve SOL için paralel veri kontrolü

Bu dalda üç varlığın saatlik, dört saatlik ve günlük kapanışları ayrı doğrulanır. Her çalışmada aynı UTC saatine ait BTC.json, ETH.json, SOL.json ve health.json üretilir. Kod emir, bildirim veya GitHub yazma işlemi yapmaz.

## Çalıştırma

Python 3.10 ve üstüyle bu dizinde çalıştırın. Özel depolar için GITHUB_TOKEN ortam değişkeninde yalnız içerik okuma izni yeterlidir.

```sh
python3 -m unittest -v
python3 shadow.py
```

Canlı okuma son tamamlanmış UTC saatini kullanır. Ağ hatası, eksik veri veya eski kapanış halinde ilgili varlık kullanılamaz olarak işaretlenir. Yeniden çalıştırmada aynı saatin çıktı dosyaları yenilenir. Main dalındaki ayrı hybrid-shadow-hourly iş akışı saatlik :40 UTC tetiklenir. Çıktılar 90 günlük GitHub Actions artifact olarak saklanır. İş akışı yalnız okuma iznine sahiptir. GitHub zamanlaması gecikebilir; hedef, gerçek çalışma anındaki son kapanıştır.

## Kaynaklar ve sınırlar

- BTC ve SOL aynı main dalındaki market_data.json ve market_structure_data.json dosyalarına bağlıdır. Kayıt kontrolleri ayrıdır. Ortak dosya kaybı ikisini de etkiler.
- ETH için experiment/v7-signal-quality-20261103 dalındaki doğrulanmış saatlik kayıt ve zaman dilimleri arası kontroller gerekir.
- V9 yalnız karşılaştırmada kullanılır. Açılış, yüksek, düşük ve kapanış tam eşit olmalıdır. Hacim için mutlak yuvarlama payı 0,000001 birimdir. Boş liste eşleşmeyi, null eksik karşılaştırmayı gösterir. availablePairs hesaplanabilir çiftleri gösterir. Korelasyon hesaplanmaz. v9IndicatorDeltas, aynı muma ait gösterge değerlerinin sayısal farkıdır; farklı EMA geçmişleri eşitlik garantisi vermez.
- Doğrulama kayıtları ve kaynak commit kimlikleri örnek rapordadır. Tek bir kapanış, strateji eşdeğerliğini veya kesintisiz çalışmayı kanıtlamaz. Canlı geçiş öncesinde bağımsız BTC ve SOL toplama, birden fazla kapanışta gösterge ve olay karşılaştırması ve dönem sınırı testleri gerekir.

## Birleşik araştırma modülleri

`integrate.py` aynı doğrulanmış veriyi 168 saatlik V7 snapshot arşiviyle birleştirir. Sadece saat kapanışı sırasında kaydedilmiş doğrulanmış paper gözlemlerini kullanır; eksik saatleri doldurmaz. Çıktılar correlation.json, signal_audit.json, backtest_audit.json ve research_summary.json dosyalarıdır.

- Korelasyon: son 168 saatin eşzamanlı ardışık 1H log getirileri; en az 24 ortak getiri. Üç varlığın ikili ilişkileri ölçülür ve kapsama açıklanır.
- Sinyal: mevcut V4/V7 gözlemleri, aynı üç kapanışın OHLCV eşleşmesi halinde gösterilir; yeni giriş veya emir üretilmez.
- Performans: V7 snapshot içinde gerçekten kaydedilmiş kapanışların tekilleştirilmiş ölçümü; yeni strateji backtest'i veya gerçekleşmiş işlem sonucu değildir. Eksik saatler, çelişkiler ve varsayımsal 9 bps/side maliyeti belirtilir. Sıfır işlemde win rate ve net R hesaplanmaz. Dondurulmuş orijinal defterler değişmez.
- Bildirim: mevcut canlı otomasyonlar çalışmaya devam eder. Araştırma çıktıları GitHub Actions artifact içinde yer alır, kullanıcıya kendi başına bildirim göndermez.

Arşiv checkout işlemi saatlik health.json içindeki doğrulanmış experiment commit'i ile sabitlenir; arşiv erişilemezse araştırma modülleri yetersiz veri gösterir, ana doğrulama dosyaları yine saklanır.
