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

## ATLAS Agent Team · Faz 2

`shared_memory.py` ve `phase2_supervisor.py`, Faz 1 çıktılarından sürümlenmiş ve yeniden üretilebilir ortak hafıza oluşturur. Hafıza salt okunurdur; olay kimlikleri deterministiktir, kaynak commit'i ve veri kapsamı saklanır. Canlı yetkisi, emir ve bildirim izni kapalıdır.

## ATLAS Agent Team · Faz 3

`analysis_agents.py` BTC, ETH ve SOL için üç analiz rolünü çalıştırır:

- SMC Agent: mevcut doğrulanmış Daily/4H/1H kayıtlarından BOS ve CHoCH olaylarını özetler. Kaynakta bulunmayan OB, FVG veya likidite seviyelerini uydurmaz.
- Trend Agent: EMA20/50/200, RSI14 ve MACD histogramını zaman dilimleri arasında karşılaştırır. Sonuç yalnızca piyasa bağlamıdır; giriş sinyali değildir.
- Macro Agent: yalnızca saat damgası ve kaynak listesi olan `macro_context.json` girdisini kabul eder. Böyle bir girdi yoksa tarafsız varsayım yapmaz; UNKNOWN/UNAVAILABLE döndürür.

Her çıktı `analysis_agents.json` içinde saklanır. Üç rol de sinyal, emir, bildirim veya risk veto yetkisine sahip değildir. Makro verisi henüz otomatik sağlayıcıya bağlanmamıştır; doğrulanmış kaynak entegrasyonu sonraki geliştirme işidir.

## Güvenlik sınırı

Faz 1–3 yalnızca `feat/agent-team-phase2-shared-memory` dalında ve read-only GitHub Actions izinleriyle çalışır. `main`, V7, V9.2, mevcut canlı bildirim görevleri ve paper defterleri değiştirilmez. Bu dalın başarılı testleri üretime geçiş veya strateji doğruluğu anlamına gelmez.


## ATLAS Agent Team · Faz 4

`risk_audit.py` iki bağımsız rol ekler:

- Risk Agent: Health ve bağımsız Audit sonuçlarını kontrol eder. Açıkça tanımlanmış `risk_policy.json` ve `research_candidate.json` yoksa pozisyon büyüklüğü veya risk onayı üretmez; politika yokluğunda HOLD verir. Politika değerleri kullanıcı tarafından belirlenmeden varsayılan risk limitleri uydurulmaz.
- Independent Audit Agent: kaynak revizyonu, hedef zaman damgası, varlık dosyaları ve önceki ajanların canlı yetkisi kapalı güvenlik bayraklarını yeniden denetler. Uyuşmazlıkta VETO verir.

Faz 4 de yalnız araştırma ortamındadır. Risk Agent emir vermez, canlı pozisyon yönetmez ve üretim sistemine erişmez.


## ATLAS Agent Team · Faz 5 (evidence-gated)

`research_engine.py` implements Research, Backtest and Optimizer roles:

- Research proposes a versioned, explicitly untested trend-agreement hypothesis only when the current verified analysis exposes a relevant conflict. It does not claim the hypothesis improves performance.
- Backtest performs chronological event replay only when `research_dataset.json` is supplied. The dataset must be schema version 1, pin the exact immutable source commit and contain closed trades with entry/exit timestamps, side, prices, trend-agreement score and recorded fee/slippage/funding costs. It uses 60/20/20 chronological train/validation/holdout splits and reports net basis-point metrics.
- Optimizer evaluates a small predeclared set of trend-agreement thresholds on training data, checks validation, then reports untouched holdout results. It never writes production parameters.

The existing 168-hour `backtest_audit.json` is a recorded paper-exit audit, not a new strategy backtest. It is not silently promoted into a backtest dataset. If the required closed-trade dataset is absent, Backtest returns `BLOCKED_INSUFFICIENT_VERIFIED_DATA` and Optimizer remains blocked. This is the expected safe result until the paper archive contains a suitable, independently validated trade-level dataset.

## Inter-agent communication and memory persistence

`agent_protocol.py` defines the versioned message schema with SHA-256 integrity. `agent_orchestrator.py` records explicit Data→Health→Repair, SMC↔Trend, Audit→Risk, Risk→Supervisor and Research→Backtest→Optimizer handoffs. Every message is validated and appended to the shared memory store.

`shared_memory_store.py` uses append-only SQLite event records and exports a JSON audit copy. The isolated GitHub Actions workflow restores and saves the database using branch-scoped GitHub Actions cache keys; cache and artifact retention are best-effort persistence, not a managed database or a guarantee of indefinite archival. The production branch is untouched.


## Macro Agent data source

`macro_feed.py` requests public FRED observations for VIX, US 10Y yields, the effective Fed funds rate, the broad dollar index and high-yield credit spreads, plus a limited GDELT crypto/macro headline list. Each value retains its observation date, source and freshness status. Stale or failed sources remain unavailable; no missing value is filled. Headlines are treated as untrusted context and are not interpreted as trading instructions. The Macro Agent emits context only and cannot create a trade signal.


Macro source collection note: `macro_feed.py` is an optional diagnostic collector, not part of the hourly production-like shadow gate. The GitHub runner currently timed out on FRED requests and received GDELT HTTP 429, and those sources do not provide reliable point-in-time release timestamps for every hourly decision. Therefore Macro remains marked PARTIAL, and the hourly Supervisor holds when a valid, pre-target `macro_context.json` is unavailable. We deliberately do not label delayed or post-close macro data as verified.


## ATLAS Agent Team · Faz 6 human-review gate

`phase6_evaluator.py` checks for a complete source-pinned replay, optimizer holdout improvement, consistent dataset hash, explicit Risk pass, independent Audit pass, available point-in-time Macro context, no unresolved SMC/Trend conflicts, all roles complete, and at least 24 distinct shadow runs with all three assets data-ready and independently audited. Missing any prerequisite returns `BLOCKED`. Passing only means eligible for a separate human review; it does not merge, deploy, alter V7/V9.2 or enable live trading.


## Paper outcome inventory and learning boundary

`paper_exit_inventory.py` scans immutable BTC/SOL and ETH forward-observation archives, verifies the observation status, no-order/no-production-change flags, timestamp window, source hashes and ETH cross-timeframe reconciliation, then records each close-confirmed hypothetical exit with its raw fields and snapshot SHA-256. It is run before Research orchestration in the isolated shadow workflow.

These records are explicitly classified as hypothetical paper exits, not broker fills. Illustrative R, reconstructed next-open prices and unverified funding/slippage are not promoted into the Phase 5 closed-trade dataset. Research receives the inventory counts and provenance as context, while Backtest remains blocked until a separate source-pinned dataset has complete entry/exit prices, timing and decomposed costs. This prevents the system from learning from invented or mislabelled execution data.


`paper_outcome_review.py` joins each validated exit to the immutable snapshot at its original BOS-watch timestamp, extracts only information known at that time, and deduplicates repeated V4/V7 variant records by underlying watch/retest/entry identity. It reports illustrative outcomes and per-asset summaries. Fewer than 30 unique outcomes are explicitly labelled insufficient for pattern claims. It does not reconstruct missing exit prices or costs, tune thresholds, or create a Phase 5 dataset. The Research Agent receives this review as context, but no strategy is changed.


`learning_engine.py` evaluates a predeclared set of watch-time features against deduplicated illustrative paper outcomes. It requires at least 30 unique outcomes with verified watch-time context before reporting exploratory associations. Any detected relationship is marked `CANDIDATE_UNTESTED` and requires a separately pre-registered chronological holdout using complete entry/exit prices and decomposed costs. Small samples are reported as insufficient; the engine cannot modify strategy parameters or production.


## Independent paper-outcome audit and variant-isolated learning

The integrated shadow workflow now runs `paper_independent_audit.py` after the raw inventory. It independently reopens each immutable exit snapshot, matches the exact raw exit record and SHA-256, loads the exact strategy variant's BOS watch event, verifies the 1–6 hour retest window and rejection candle, reconstructs the ATR-buffered stop, checks next-1H-open entry, and replays every hourly OHLC candle through the recorded exit using stop-first collision handling and the simulator's partial TP/time-exit rules. It separately recomputes illustrative net R from the declared per-side cost assumption. A missing hourly snapshot may be replaced only by the official Binance monthly 1H archive after its published ZIP checksum, complete-month candle count and exact symbol/month URL are verified. If neither source supplies the candle, or a snapshot exists but fails validation, the record is rejected; candles are never interpolated.

Only `INDEPENDENTLY_REPLAYED_HYPOTHETICAL_OUTCOME` rows can enter `learning_engine.py`. Outcomes remain separate by V4 baseline, V7 signal filter and V7 signal-plus-retest; cross-variant pooling and feature borrowing are prohibited. Each variant requires at least 50 independently replayed observations, with at least 30 chronological training and 15 later validation observations. A candidate association must retain direction and minimum magnitude in both segments. Even then it is only an exploratory candidate for a future paper-forward test, never an optimizer parameter or production signal.

The validator proves internal consistency against the archived snapshots and the documented simulator rules. It does not prove upstream market-data correctness, real fills, funding, spread, order-book impact or realized account P&L. Current sample sizes are far below the learning threshold, so the correct result is **insufficient sample**, not a strategy conclusion.
