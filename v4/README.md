# ATLAS V4 canlı sanal motor

Her saat BTC, ETH ve SOL için ayrı ayrı V4 durumunu hesaplar ve ana dizindeki
`v4_state.json` dosyasına yazar. Gerçek emir vermez, fonlama maliyeti dahil değildir.

- `stage`: WAIT, A1 (erken uyarı), A2 (sinyal gelişiyor), A3 (sanal giriş teyidi)
- `setup.score` / `setup.points`: toplam puan ve hangi maddeden geldiği
- `openPaperTrade`: açık V4 sanal işlemi (giriş, stop, hedef)
- `zoneEntries.FVG` / `zoneEntries.OB`: BOS sonrası bölgenin yakınına dönüşte ikinci sanal giriş
- `patterns`: yuvarlak ve ikili dip/tepe. Yalnızca nottur, puana ve girişe etki etmez
- `events`: son 24 saatin olayları. `new: true` yalnızca son kapanan saatin olayıdır
- `status: DATA_MISSING`: o coin için veri doğrulanamadı, puan üretilmedi

İleriye dönük kayıt 23 Aralık 2026 03:00 TSİ'de (00:00 UTC) başlar. Son saatlerin hacmi
arşiv dosyası çıkınca kesinleşir, bu yüzden çok yeni bir kayıt sonradan düzeltilebilir.
