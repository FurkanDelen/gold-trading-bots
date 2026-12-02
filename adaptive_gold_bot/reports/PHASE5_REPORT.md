# Faz 5 Raporu — Adaptif Motor, Risk Kontrolleri, Kâğıt Üzerinde Canlı Deneme

Oluşturma: 2026-12-02 · Testler: 59/59 · Yapılandırma: `config/adaptive.yaml` (testlerden önce yazıldı)

## Bileşenler
- `market_regime/detector.py` — TRENDING / RANGING / HIGH_VOLATILITY / LOW_VOLATILITY / UNCERTAIN (H1, sadece kapanmış barlar)
- `adaptive/engine.py` — etkin stratejileri çalıştırır, sinyale rejim etiketi koyar, izinli olmayan rejimleri eler,
  giriş filtrelerini uygular, aynı anda gelen zıt sinyalleri iptal eder, aynı yönde önceliği yüksek olanı seçer
- `risk/risk_manager.py` — lot hesabı, günlük %2 zarar ve 3 ardışık kayıp kilidi, **%10 max düşüş kilidi**,
  **spread filtresi** (> 1,00 $), **seans filtresi** (NY 16:30–18:30), **acil durdurma** (`EMERGENCY_STOP` dosyası)
- `notifications/telegram_bot.py` — başlangıç, MT5 bağlantı kopması/gelmesi, rejim değişimi, sinyal, kapanış,
  günlük zarar limiti, günlük rapor. Token sadece ortam değişkeninden, loglanmaz.
- `main.py` — **kâğıt** döngüsü: canlı MT5 verisi, gerçek emir yok (`LIVE_TRADING=False` zorunlu)

## Etkin strateji
Sadece **C (trend içinde geri çekilme, M5)** — Faz 4'te elenmeyen tek aday. Diğer 7 strateji kodda, kapalı.
Faz 4 rejim örneklemleri çok küçük olduğundan C hiçbir rejimde kısıtlanmadı; rejim sadece kaydediliyor.

## Backtest (eğitim + doğrulama, test dönemi hâlâ mühürlü)
| | İşlem | Getiri | Kâr fak. | Ort. R | Max DD |
|---|---|---|---|---|---|
| C tek başına | 132 | +9,4% | 1,24 | +0,14 | 6,0% |
| Adaptif motor (C + filtreler + DD kilidi) | 127 | +9,5% | 1,25 | +0,15 | 4,2% |
Seans filtresi 9 sinyali eledi; spread, rejim ve çakışma filtresi bu dönemde hiçbirini elemedi.

## Doğrulanan davranışlar (testler)
- Max düşüş kilidi tetiklenince kalıcı; backtestte yeni girişleri engelliyor
- Acil durdurma dosyası tüm sinyalleri durduruyor
- Zıt yönlü eşzamanlı sinyaller iptal ediliyor
- Telegram kimlik bilgisi yoksa mesaj gönderilmiyor ve hata yutulmuyor (False + log)
- **Kâğıt döngüsü tekrarı:** geçmiş veri bar bar beslenince kâğıt işlem backtest ile aynı yerde açılıp aynı R ile kapanıyor
- Az sayıda bar isteyen veri çekme hatası bulundu ve düzeltildi (H4: 600 bar)

## Çalışan süreç
`start_paper.bat` → `python main.py` (kâğıt mod). Durum: `logs/paper_state.json`, log: `logs/paper.log`.
Asya kırılımı sinyal botu ayrı süreç olarak dokunulmadan çalışıyor.

## Sınırlamalar
- Kâğıt döngüsü giriş fiyatını "sinyal barının kapanışı" olarak gösteriyor; takip motoru ise sonraki açılış + spread + kayma ile doldurur (backtest ile aynı).
- Kâğıt pozisyonlar 10.000 $ hayali bakiyeyle boyutlanıyor.
