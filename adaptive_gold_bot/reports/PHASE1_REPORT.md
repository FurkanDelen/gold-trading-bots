# Faz 1 Raporu — Ortam, MT5 ve Veri Kalitesi

Oluşturma: 2026-12-02 · Ham sonuçlar: `reports/phase1_data_quality.json` · Script: `phase1_data_check.py`
Bu fazda hiçbir emir gönderilmedi. `LIVE_TRADING = False`.

## 1. Çalışma alanı
- Proje klasörü: JARVIS ana klasörü (Phase 1 sırasında git deposu değildi).
- Yeni sistem ayrı klasörde: `adaptive_gold_bot/`. Mevcut dosyalara dokunulmadı.
- Çalışan **Asya kırılımı sinyal botu** (`ict_signal_bot/asia_live.py`) olduğu gibi bırakıldı.
- Mevcut `ict_signal_bot/` içinde yeniden kullanılabilir parçalar var: bid/ask simülasyonu, oturum mantığı, testler.

## 2. Ortam
| Bileşen | Durum |
|---|---|
| Python | 3.11.9 ✅ |
| MetaTrader5 | 5.0.6231 ✅ (terminal build 6230) |
| pandas / numpy / matplotlib | ✅ |
| pytest / python-dotenv / sqlite3 | ✅ |
| TA-Lib, vectorbt, plotly, PyYAML, scipy | ❌ yüklü değil |

Öneri: göstergeler pandas ile yazılsın (TA-Lib'in Windows'ta C kütüphanesi gerekir). Backtest motoru kendi event-driven motorumuz olsun (vectorbt yerine; bid/ask ve stop/hedef sırası üzerinde tam kontrol için). Sadece **PyYAML** kurulması önerilir (strategies.yaml için).

## 3. MT5 hesabı ve sembol
- Hesap: **DEMO**, USD, kaldıraç 1:1000, margin call %50, stop-out %20.
- Sunucu saati: UTC+2 (kış) → **NY+7**, yaz/kış ABD saatiyle birlikte değişir. Günlük kapanış/açılış: sunucu 00:00–01:00 (veride ilk bar 01:00 → doğrulandı).
- Altın sembolü: **`GOLD`** (`XAUUSD` yok). Ayrıca `GOLD24-7` (spread çok daha geniş, kullanılmamalı), `XAUEUR`, `XAUJPY`.

| Özellik | Değer |
|---|---|
| Sözleşme | 1 lot = 100 oz |
| Fiyat adımı / değeri | 0.01 / 1 lot'ta 1$ |
| 0.01 lot, 1.00$ hareket | 1.00$ |
| Min lot / adım / max | **0.01** / 0.001 / 50 |
| Stop level / freeze level | 0 / 0 |
| Emir tipi | Market execution, IOC dolum |
| Anlık spread | ~0.55$ |
| Swap (puan, 1 lot, gece) | alış −69.5 (≈ −%7/yıl) · satış +15.07 · Çarşamba ×3 |
| 0.01 lot marjin | 3.62$ |

⚠️ Minimum lot 0.01 → 200$ hesapta 0.5% risk (1$) çoğu stop mesafesi için **uygulanamaz**.

## 4. Tarihsel veri (GOLD)
| TF | Bar | Başlangıç | Gerçek aralık başlangıcı | Medyan spread | Spread=0 | Açıklanamayan boşluk | Hatalı bar |
|---|---|---|---|---|---|---|---|
| M5 | 98,999 | 2025-07-10 | 2025 | 0.40$ | %0 | 0 | 0 |
| M15 | 98,999 | 2022-09-22 | 2022 | 0.29$ | %0 | 0 | 0 |
| H1 | 83,584 | 2001-06-04 | **2013** | 0.30$ | %11.7 | 0 | 0 |
| H4 | 24,048 | 2001-06-04 | **2013** | 0.30$ | %20.6 | 0 | 0 |
| D1 | 6,630 | 2001-06-04 | 2001 | 0.30$ | %52.8 | 0 | 0 |

Bulgular:
- Tekrarlanan zaman damgası, sıra hatası, geçersiz OHLC: **yok**.
- Boşlukların tamamı hafta sonu, günlük ara veya tatil olarak açıklanıyor.
- **H1/H4'te 2013 öncesi aslında günlük barlar** — gün içi strateji testlerinde kullanılmamalı.
- M5 sadece ~17 ay, M15 ~4 yıl (terminal "Max bars in chart" = 100000 sınırı).
- Eski verilerde spread kaydı eksik (H1 %12, D1 %53 sıfır) → backtestte en az medyan spread (0.30–0.40$) uygulanmalı.
- "Anormal hareketler" kontrol edildi: büyük çoğunluğu sunucu 15:30 (NY 08:30, ABD veri saati) ve bilinen olaylar (2008-09, 2013-04 çöküşü). Veri hatası değil, **gerçek** hareketler.

## 5. Tick / Bid-Ask ve makro veri
- Tick verisi: sadece **son birkaç saat**; daha eski tick verisi terminalden alınamıyor → backtestler OHLC tabanlı olacak. Sınırlama: bar içi sıra bilinmez (stop ve hedef aynı barda ise kayıp sayılacak), ask = bid + bar spreadi varsayılacak.
- DXY: sadece `USDX-DEC26` vadeli CFD (D1, 2012'den beri, vade geçişleri belirsiz). ABD 10 yıllık faiz: **yok**. Ekonomik takvim: **yok**.
  → Strateji H için dış veri gerekir (ör. FRED); yoksa filtre güvenle kapalı kalacak.

## 6. Önceki araştırmalardan bilinenler (aynı veri)
Bu klasörde daha önce yapılan testlerde maliyet sonrası **kalıcı avantaj bulunamadı**: ICT/likidite süpürme, order block, Silver Bullet, seans kırılımı, ortalamaya dönüş, Donchian/MA/momentum. Yeni sistem bu sonuçları bağımsız, tek bir motorla yeniden ölçecek; önyargıyla değil veriyle karar verilecek.
