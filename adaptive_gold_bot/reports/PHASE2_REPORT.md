# Faz 2 Raporu — Strateji Uygulaması

Oluşturma: 2026-12-02 · Sinyal sayımı: `reports/phase2_signal_census.json` (`python phase2_signal_census.py`)
Bu fazda işlem simülasyonu **yok**; kâr/zarar Faz 3'te ölçülecek. Hiçbir emir gönderilmedi.

## Yapı
- `strategies/indicators.py` — EMA, SMA, ATR/ADX/RSI (Wilder), Bollinger, Keltner, oturum VWAP (tick hacmi), swing noktaları
- `strategies/base_strategy.py` — `Signal` nesnesi, `Strategy` arayüzü, `align()` (üst zaman dilimi: sadece **kapanmış** bar)
- `data/timeutils.py` — sunucu → NY / UTC / Londra, ABD ve İngiltere yaz saati kuralları
- `config/strategies.yaml` — tüm parametreler (optimize edilmedi, yaygın varsayılanlar)
- `strategies/registry.py` — 8 stratejiyi yapılandırmadan kurar

## Stratejiler ve sinyal sayıları
| | Strateji | TF | Veri dönemi | Sinyal | Yılda | Emir |
|---|---|---|---|---|---|---|
| A | Trend takibi (EMA50/200 + ADX + 20 bar kırılımı, ATR stop, trend dönünce çıkış) | H1 | 2013–2026 | 1715 | 127 | piyasa |
| B | Önceki gün tepe/dip kırılımı (kapanış teyidi, ATR filtresi, opsiyonel retest) | H1 | 2013–2026 | 1995 | 148 | piyasa |
| C | Çoklu zaman dilimi geri çekilme (H4+H1 trend, M15 RSI, M5 EMA20 teyidi) | M5 | 2025–2026 | 254 | 182 | piyasa |
| D | Ortalamaya dönüş (ADX<20, Bollinger, RSI, VWAP, dönüş teyidi) | M15 | 2022–2026 | 51 | 12 | piyasa |
| E | Seans açılış aralığı kırılımı (Londra 08:00 / NY 08:30, yaz saati doğru) | M15 | 2022–2026 | 1421 | 339 | piyasa |
| F | Likidite süpürme + MSS + FVG (killzone, limit FVG ortası) | M15 | 2022–2026 | 337 | 80 | limit |
| G | Volatilite sıkışması (BB Keltner içinde ≥6 bar, bant dışı kapanış + momentum) | H1 | 2013–2026 | 556 | 41 | piyasa |
| H | Makro filtre (A + DXY trendi, sadece altın-DXY korelasyonu < −0,3 iken) | H1 | 2013–2026 | 1244 | 92 | piyasa |

Notlar:
- **D** yılda ~12 sinyal üretiyor → Faz 3'te güvenilir sonuç için az olabilir (filtreler gevşetilmeyecek, sadece raporlanacak).
- **C** sadece ~17 aylık M5 verisiyle test edilebilir.
- **H**: ABD 10 yıllık faizi ve ekonomik takvim MT5'te yok → bu iki filtre kapalı; DXY vekili `USDX-DEC26` (vade geçişleri belirsiz).
- VWAP gerçek hacim değil tick hacmiyle hesaplanıyor (CFD sınırı).

## Testler (29/29 geçiyor)
- Göstergeler: geleceğe bakmama, RSI/ADX uç durumları, swing noktaları
- Zaman: ABD yaz saati sınırları, ABD–İngiltere yaz saati farkının olduğu haftalarda Londra açılışı
- Çoklu zaman dilimi: M5 barı, kapanmamış H1 barını göremez
- Her strateji için sentetik giriş kuralı testi (A, B, D, E, G, H), A için çıkış kuralı testi
- 8 stratejinin hepsi gerçek veride: sinyal üretiyor, stop doğru tarafta, açıklaması var, ve **veri bir tarihte kesilince önceki sinyaller değişmiyor** (look-ahead yok)
- F için alış/satış simetri testi
