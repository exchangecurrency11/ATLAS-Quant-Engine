# ATLAS Desk · Araştırma sürümü 0.1

Python 3.10+ ve tarayıcı yeterlidir. Harici paket, ChatGPT, OpenAI anahtarı veya borsa hesabı gerekmez. GitHub ve haber kaynaklarına internet erişimi gerekir. Emir göndermez.

## Başlangıç

ZIP paketinde ATLAS.html geçmiş verili, çevrimdışı bir paneldir. Bu dosya 21 Aralık 2026 saat 13.00 TSİ kaydını gösterir. GitHub kaynak sürümünde örnek veriyi önce `python3 replay.py` ile indir. ZIP içinde zaten hazırdır.

- Örnek paneli üretmek için `python3 desk.py --open` çalıştır.
- Bir kerelik güncel kontrol için `python3 desk.py --live --open` çalıştır.
- Sürekli izleme için `python3 desk.py --live --watch --open` çalıştır. Windows'ta python3 yerine python kullan. Windows için Baslat.bat ve macOS için Baslat.command aynı izlemeyi başlatır. Durdurmak için Ctrl+C kullan.
- Testleri bu dizinde `python3 -m unittest -v` ile çalıştır.

Bilgisayar açık ve işlem çalışır durumda olmalıdır. Saatin 18. dakikasından önce açılırsa o dakikayı bekler. Sonrasında açılırsa o saati hemen kontrol eder. Veri hatasında aynı kapanış için 60 ve ardından 120 saniye bekler. Kapanış atlanırsa eski sinyali sonradan üretmez. Açık panel üç dakikada bir yerel dosyayı yeniler. Paneldeki zamanı mutlaka kontrol et. Uyku ve ağ kesintilerinde boşluk oluşabilir.

## Kayıt ve bildirim

Kullanıcı ev dizinindeki AtlasDesk/demo ve AtlasDesk/monitor klasörleri ayrıdır. ATLAS.html son rapor, zaman damgalı JSON son deneme, atlas.db her saat için ilk sonuç, denetim günlüğü ve gönderim kayıtlarıdır. --out ile ana dizin seçilebilir. Aynı klasörde tek izleyici kullan.

Her 4 saatlik kapanışta üç varlık için ortak rapor, UTC 00 kapanışında günlük rapor ve yalnız yeni sanal giriş koşulunda ayrı 1H uyarısı yazılır. Diğer saatlerde veri hataları ayrı kaydedilir. Yerel .txt kutusu varsayılandır. Telegram isteğe bağlıdır. ATLAS_BOT_TOKEN ve ATLAS_CHAT_ID ortam değişkenlerini güvenli şekilde ayarla, bot ile özel sohbeti başlat ve komuta --telegram ekle. Anahtarları dosyaya veya GitHub'a yazma. Telegram kısa özet ve paneli HTML eki olarak alır. Gönderim sonucu belirsizse aynı bildirim tekrar yollanmaz. delivery tablosunda unknown durumunu kontrol et. Gerçek Telegram teslimi ayrıca sınanmalıdır.

## Yedi bileşen ve sınırlar

1. Veri kontrolü her varlığı ayrı değerlendirir. BTC ve SOL için main dosyalarının ayrı sürümleri, V7 için ortak sabit sürüm okunur. BTC/SOL fiyat dosyası özeti yeniden hesaplanır. Ham periyot kaynakları olmadığı için diğer SHA256 alanlarında biçim denetlenir. ETH için iki çapraz doğrulama sayacı 5 olmalıdır. Yapı saati yanlışsa ilgili varlık engellenir.
2. Teknik analiz 1G, 4H ve 1H EMA20/50 dizilimini, RSI ve MACD histogramını, son teyitli yapıyı ve yakın OB/FVG alanlarını kullanır. Kayıtlar yeterliyse grafik en fazla 12 ardışık kapalı 4H mum gösterir. Bölgeler adaydır.
3. Risk filtresi V7 sanal durumunu ve kapanışa göre yüzde 0,1–4 stop aralığını kontrol eder. Açık sanal pozisyon, eksik varlık veya eşzamanlı birden çok aday varsa yeni risk alınmaz. Gerçek hesap büyüklüğü, kaldıraç, tasfiye ve korelasyon hesaplanmaz.
4. Geçmiş test kendi kaydedilmiş sanal kararlarını sonraki saatlik mumun açılışından itibaren ölçer. Stop görülürse stop, aksi halde kapanış fiyatı kullanılır. Yön başına 9 baz puan varsayımsal toplam işlem maliyeti uygulanır. Fonlama dahil değildir. Bu bir saatlik tanı testi V7 stratejisinin tam getirisi değildir. Boşluklar atlanır.
5. Haber kontrolü Bitcoin Core, Ethereum, Solana durumu ve Fed kaynaklarında sınırlı başlık taraması yapar. Erişim hatası ve kritik olay yeni kararı engeller. Geçmiş örneğe güncel haber katılmaz.
6. Karar için güncel V7 bekleyen sanal giriş, üç dönem uyumu ve risk onayı gerekir. Bu ATLAS Desk araştırma kuralıdır, mevcut strateji veya ChatGPT görevlerini değiştirmez.
7. Rapor ve olay bildirimleri ayrı kimlikle saklanır. GitHub okuma sınırlarında gerekirse yalnız içerik okuma yetkili GITHUB_TOKEN ortam değişkeni kullan. Kaynaklar ve bildirimler dış hizmetlere bağlıdır.

## TP araştırması · 0.2

LONG veya SHORT teyidinde referans olarak kapanışı kullanır. R, giriş ile stop arasındaki mutlak mesafedir. TP1, TP2 ve TP3 olumlu yönde sırasıyla 1R, 2R ve 3R uzaklıktadır. Bunlar maliyet öncesi mekanik seviyelerdir. BEKLE ve doğrulanmamış durumlarda yeni hedef yoktur.

Sanal işlem izleme sonraki saatlik açılışla hedefleri tekrar hesaplar. Bu, izleyicinin bildirimi geldiğinde o fiyattan işlem yapılabildiği anlamına gelmez. Stop yönü veya mesafesi geçersizse işlem iptal olur. Her hedefte üçte bir çıkış, sabit stop, aynı mumda stop önceliği, stopun ötesinde açılırsa daha kötü açılış, 24 saat sonunda kalan kısmın kapanıştan çıkışı uygulanır. Ücret ve kayma toplamı yön başına 9 baz puan varsayılır. Fonlama hariçtir. BTC-tp.json, ETH-tp.json ve SOL-tp.json yerel sonuçlardır. İlk saat tanı testi ayrı gösterilir.

Arşiv deneyi için ZIP içindeki AtlasDesk klasöründen macOS/Linux üzerinde:
```sh
export PYTHONPATH="$PWD/archive_engine"
for s in BTCUSDT ETHUSDT SOLUSDT; do python3 compare_tp.py "$s"; done
python3 verify_tp.py .
```
Windows PowerShell:
```powershell
$env:PYTHONPATH = "$PWD/archive_engine"
foreach ($s in "BTCUSDT","ETHUSDT","SOLUSDT") { python compare_tp.py $s }
python verify_tp.py .
```
İndirme Binance USD-M aylık arşivlerine ağ erişimi gerektirir. A dönemi Aralık 2024–Kasım 2025, B dönemi Aralık 2025–Kasım 2026. Öncesinde üç aylık gösterge geçmişi var. Dönem sonunu aşan 24 saatlik pencereler dışarıda kalır. Girişler V7_signal_filter geçmiş simülasyonuna sabitlenir. Çıkış değişince yeniden giriş değişmez. strict=1 üç zaman diliminde EMA ve kapanıştaki stop mesafesi filtresidir. Geçmiş haber, eşzamanlı portföy veto koşulları ve yayın gecikmesi modellenmez. Bu canlı işlem raporu veya tam bir portföy testi değildir.
