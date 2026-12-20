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
