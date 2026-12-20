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

## ATLAS Agent Team · Faz 1

`agent_team.py`, hibrit saatlik akışta Data Health, Repair ve Audit rollerini Supervisor ile birleştiren deterministik Python uygulamasıdır.

- Health: doğrulanmış kapanışlar, mevcut V7 paper kaydı, veri uyuşmazlığı ve V9 karşılaştırmasının kapsamı.
- Repair: hata nedeni, logdaki hacim farkını yeniden hesaplama, yedek kaynak kanıtı ve önerilen düzeltme adımı. Kod değiştirmez.
- Audit: zaman damgası ve OHLCV'yi ayrı hesapla kontrol eder; ETH arşiv kanıtının kapsamasını, kayıtlı SHA256 bildirimlerini, 24 kapalı 1H mumu ve düzeltme satırlarını kontrol eder. ZIP dosyalarının kendisini yeniden indirmez; önceki doğrulama kanıtı ile yeni kontrolden geçen alanları ayırır. Uyumsuzlukta yalnız ilgili varlığın araştırma uygunluğu veto edilir.
- Supervisor: ayrı rol kararları ve araştırma uygunluğu. Canlı sinyal, emir veya bildirim üretmez; V7/V9.2 motorlarına hiçbir müdahale yapmaz.
- Ortak hafıza ilk aşama: son 48 saatlik sabitlenmiş V7 kayıtlarından olay kimlikleri, doğrulanmış yedek kaynak saatleri ve eksik gözlemler. `agent_decisions.json` ve `incident_memory.json` her koşunun 90 günlük artifact içinde saklanır.

Bunlar bağımsız LLM süreçleri değildir. AI API, kendiliğinden hipotez geliştiren Research Agent, otomatik backtest/optimizer, makro ajanı ve kalıcı uzun vadeli ortak hafıza sonraki fazlardır. Mevcut saatlik verilerin güncelliği ve arşiv checkout başarısı her koşuda yeniden değerlendirilir.
