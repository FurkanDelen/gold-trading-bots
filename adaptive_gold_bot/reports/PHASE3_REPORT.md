# Faz 3 Raporu — Backtest ve Strateji Karşılaştırması

Oluşturma: 2026-12-02 · Ham sonuçlar: `reports/phase3_comparison.json`, tüm işlemler: `reports/results.db` (SQLite)
Komut: `python -m research.strategy_comparison` · Testler: 41/41

## Ortak varsayımlar (8 strateji için aynı)
- Başlangıç: 10.000 $, işlem başına risk %0,5, aynı anda en fazla 1 pozisyon, yeni sinyal pozisyon açıkken yok sayılır
- Fiyat: MT5 bid barları; ask = bid + bar spreadi (en az 0,30 $); kayma: piyasa/stop dolumlarında 0,10 $
- Swap: XM'in bugünkü oranları (alış −69,5 / satış +15,07 puan, Çarşamba ×3); komisyon 0
- Lot: gerçek sözleşme (100 oz), en küçük 0.01, adım 0.001, aşağı yuvarlama
- Risk kilitleri (varsayılan): günlük %2 zarar ve üst üste 3 kayıpta o gün durma
- Bar içi sıra bilinmediği için stop ve hedef aynı bardaysa **stop** sayılır; dolum barında hedef sayılmaz
- Bölüm: her stratejinin verisi %50 eğitim / %20 doğrulama / %30 test. **Test dönemi mühürlü**: sinyaller test başlangıcından önce kesilmiş veriyle üretildi.

## Sonuçlar
| Strateji | Dönem | İşlem | Getiri | Kâr fak. | Kazanma | Max DD | Sharpe | Sortino | Ort. R | t | Ort. süre | Kârlı ay |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A Trend takibi (H1) | Eğitim 2013–2020 | 463 | −13,2% | 0,91 | 33,5% | 18,9% | −0,33 | −1,20 | −0,06 | −0,9 | 30 s | 43% |
| | Doğrulama 2020–2022 | 185 | −14,3% | 0,77 | 29,2% | 16,1% | −1,08 | −3,84 | −0,17 | −1,7 | 26 s | 33% |
| B Önceki gün kırılımı (H1) | Eğitim | 835 | −36,0% | 0,86 | 32,8% | 41,6% | −0,82 | −2,95 | −0,10 | −2,2 | 16 s | 35% |
| | Doğrulama | 353 | −10,9% | 0,91 | 32,9% | 21,3% | −0,50 | −1,92 | −0,06 | −0,8 | 14 s | 42% |
| C Geri çekilme (M5) | Eğitim 07/25–03/26 | 100 | +11,8% | 1,44 | 45,0% | 6,0% | 1,93 | 3,20 | +0,23 | 1,7 | 6 s | 67% |
| | Doğrulama 03/26–07/26 | 32 | −2,2% | 0,80 | 28,1% | 4,1% | −1,08 | −1,49 | −0,14 | −0,6 | 4 s | 25% |
| D Ortalamaya dönüş (M15) | Eğitim 2022–2024 | 25 | −6,4% | 0,37 | 24,0% | 7,9% | −1,53 | −1,31 | −0,53 | −2,6 | 6 s | 24% |
| | Doğrulama 2024–2025 | 11 | −3,6% | 0,22 | 9,1% | 4,2% | −2,12 | −2,85 | −0,68 | −2,3 | 2 s | 13% |
| E Seans kırılımı (M15) | Eğitim | 549 | −28,6% | 0,79 | 35,2% | 31,0% | −1,59 | −5,68 | −0,12 | −2,4 | 4 s | 42% |
| | Doğrulama | 255 | −1,0% | 0,98 | 39,2% | 9,9% | −0,07 | −0,19 | −0,00 | −0,1 | 5 s | 45% |
| F Likidite süpürme (M15) | Eğitim | 83 | −2,7% | 0,90 | 33,7% | 4,4% | −0,29 | −0,47 | −0,06 | −0,4 | 3 s | 46% |
| | Doğrulama | 35 | +2,6% | 1,27 | 40,0% | 2,7% | 0,68 | 1,02 | +0,15 | 0,6 | 2 s | 70% |
| G Volatilite sıkışması (H1) | Eğitim | 277 | −11,9% | 0,88 | 32,5% | 14,2% | −0,38 | −1,01 | −0,09 | −1,0 | 15 s | 46% |
| | Doğrulama | 117 | +1,2% | 1,03 | 35,9% | 10,5% | 0,12 | 0,80 | +0,03 | 0,2 | 14 s | 48% |
| H Makro filtre (H1) | Eğitim | 343 | −11,0% | 0,90 | 32,9% | 16,2% | −0,32 | −0,92 | −0,06 | −0,8 | 29 s | 42% |
| | Doğrulama | 136 | −10,4% | 0,78 | 29,4% | 14,8% | −0,89 | −2,82 | −0,16 | −1,4 | 23 s | 28% |

Risk kilitleri kapalıyken ortalama R neredeyse aynı (fark ≤ 0,02R) → sonuçları kilitler değil stratejilerin kendisi belirliyor.

## Değerlendirme
- **Hiçbir strateji hem eğitimde hem doğrulamada kârlı değil.**
- C eğitimde iyi (+0,23R, 100 işlem) ama doğrulamada zararda (32 işlem) — veri çok kısa (M5 ≈ 17 ay).
- F ve G doğrulamada hafif artı ama eğitimde eksi; F'nin işlem sayısı güvenilirlik için düşük.
- D yılda ~12 işlemle güvenilir değil ve her iki dönemde de belirgin zararda.
- H (DXY filtresi), A'yı iyileştirmiyor.
- Swap uzun süreli H1 stratejilerinde (A, B, G, H) belirgin maliyet (A eğitimde −1.056 $).

## Sınırlamalar
- Tick verisi yok: OHLC barlarıyla bar içi sıra bilinmiyor (ihtiyatlı varsayım: stop önce).
- Swap tüm geçmiş için bugünkü oranlarla hesaplandı (geçmişte faizler farklıydı).
- Eski barlarda spread kaydı eksik → 0,30 $ taban uygulandı.
- M5 (~17 ay) ve M15 (~4 yıl) verisi kısa; C, D, E, F için sonuçlar istatistiksel olarak zayıf.
- Parametreler Faz 2 varsayılanları; hiç optimize edilmedi.
