# Forex İşlem Stilleri — İşlem Sayısı ve Kazanma Oranı

Kazanma oranı (win rate) tek başına bir şey söylemez: kâr = kazanma oranı × ortalama kazanç − kaybetme oranı × ortalama kayıp.
Yüksek kazanma oranı genelde küçük hedef + büyük stop demektir. Aşağıdaki "tipik" değerler literatür ve
yaygın uygulamadan derlenmiş genel aralıklardır; "Test" sütunu bu projede gerçek veriyle ölçülenleri gösterir.

| # | Stil | Zaman dilimi | Günde işlem | Tipik kazanma oranı | Tipik R:R | Ana risk | Bu projede test |
|---|------|--------------|-------------|---------------------|-----------|----------|-----------------|
| 1 | Scalping | M1–M5, saniye–dakika | 10–50 | %55–70 | 1:0.5–1:1 | Spread/komisyon kârı yer; perakendede genelde negatif | Kısmen (M5 ICT) — maliyet sonrası negatif |
| 2 | Seans kırılımı (Asya/Londra/NY açılış aralığı) | M15–H1 | 1–3 | %40–50 | 1:1–1:2 | Sahte kırılım, kayma | **Evet — en iyi sonuç** |
| 3 | Ortalamaya dönüş (RSI2, Bollinger) | M15–H1 | 1–5 | %60–75 | 1:0.5–1:1 | Trend günlerinde büyük kayıp | Bu turda test |
| 4 | Asya seansı aralık işlemi (fade) | M15–H1 | 1–3 | %60–70 | ~1:1 | Asya'da sert haber | Bu turda test |
| 5 | Trend takibi / swing | H4–D1 | haftada birkaç | %30–40 | 1:3+ | Uzun yatay dönemler, swap | Evet — kâr az, işlem çok az |
| 6 | Pozisyon / momentum | D1–W1 | ayda birkaç | %35–45 | 1:3+ | Swap, uzun düşüşler | Evet — işlem çok az |
| 7 | Carry trade (faiz farkı) | D1+ | çok az | swap geliri | — | Ani kur çöküşleri | Hayır (geçmiş swap verisi yok) |
| 8 | Haber işlemi | M1–M5 | haftada 1–3 | değişken | değişken | Aşırı kayma, spread açılması | Hayır (haber takvimi verisi yok) |
| 9 | Parite arbitrajı / korelasyon | M15–H1 | 1–10 | %60–70 | ~1:1 | Korelasyon kırılması | Hayır |
| 10 | ICT / SMC | M1–H1 | 0–3 | %30–45 | 1:2–1:3 | Kurallar öznel | **Evet — kalıcı kâr yok** |
| 11 | Fiyat formasyonları (pin bar, yutan mum) | H1–D1 | 0–2 | %40–50 | 1:1.5–1:2 | Kodlanınca avantaj genelde kaybolur | Hayır |
| 12 | **Grid** | her biri | çok | **%80–95** | çok küçük | **Hesap patlaması (tail risk)** | Bu turda gösterim |
| 13 | **Martingale** | her biri | çok | **%90+** | çok küçük | **Hesap patlaması kesin gibi** | Bu turda test |

## İşlem sayısını artırmanın güvenli yolları
1. **Daha fazla piyasa:** Aynı kuralı çok sayıda piyasada çalıştırmak. Kural değişmediği için geçmişe uydurma riski düşük.
2. **Birbirini tamamlayan stiller:** Kırılım (trend günleri) + ortalamaya dönüş (yatay günler) aynı anda.
3. **Daha fazla seans:** Londra kırılımına NY açılışı kırılımını eklemek.

## Kazanma oranını "sahte" artıran yollar (kaçınılmalı)
- Martingale / grid: Kazanma oranı %90'ı geçer, ama tek kötü seri hesabı sıfırlar.
- Hedefi küçültüp stopu büyütmek: Kazanma oranı artar, toplam kâr artmaz.
- Geçmişe uydurulmuş filtreler: Testte %80 görünür, canlıda çöker.
