# Faz 4 Raporu — Dayanıklılık Araştırması

Oluşturma: 2026-12-02 · Ham sonuçlar: `reports/phase4_robustness.json` · Komut: `python -m research.robustness`
Ön kayıt: `config/robustness.yaml` (sonuçlardan önce yazıldı). Testler: 47/47.

## Yöntem
- **Walk-forward:** eğitim+doğrulama dönemi 8 eşit parçaya bölündü; 3 parçada 9 parametre kombinasyonu içinden en yüksek ort. R seçildi, sonraki 1 parçada ölçüldü; 5 kez kaydırıldı. 5 görülmemiş parça birleştirildi.
- **Kapı (test dönemini açmak için):** birleşik ≥ 60 işlem, ort. R ≥ +0,05, kâr faktörü ≥ 1,10, spread ×1,5'te ort. R > 0.
- **Hassasiyet:** 9 kombinasyonun tüm eğitim+doğrulamada ort. R'si.
- **Monte Carlo:** varsayılan parametrelerin işlemleri 5.000 kez yeniden örneklendi (%0,5 risk).
- **Stres:** spread ×1,5 / ×2, kayma ×2 / ×3, ikisi birlikte.
- **Rejim:** her işlemin girişindeki H1 piyasa rejimi (`market_regime/detector.py`).

## Sonuçlar
| Strateji | WF işlem | WF ort. R | WF kâr fak. | Spread ×1,5 | Pozitif kombinasyon | MC zarar olasılığı | Kapı |
|---|---|---|---|---|---|---|---|
| A Trend takibi | 323 | −0,11 | 0,84 | −0,12 | 0/9 | %95 | ❌ |
| B Önceki gün kırılımı | 636 | −0,05 | 0,93 | −0,09 | 0/9 | %99 | ❌ |
| **C Geri çekilme (M5)** | **49** | **+0,25** | **1,51** | **+0,18** | **9/9** | **%13** | ❌ (işlem < 60) |
| D Ortalamaya dönüş | 96 | −0,12 | 0,82 | −0,13 | 3/9 | %100 | ❌ |
| E Seans kırılımı | 446 | −0,04 | 0,93 | −0,07 | 0/9 | %98 | ❌ |
| F Likidite süpürme | 71 | −0,27 | 0,63 | −0,29 | 2/9 | %51 | ❌ |
| G Volatilite sıkışması | 165 | −0,02 | 0,97 | −0,06 | 3/9 | %80 | ❌ |
| H Makro filtre | 304 | −0,12 | 0,83 | −0,17 | 0/9 | %93 | ❌ |

**Hiçbir strateji kapıyı geçmedi → test dönemi mühürlü kaldı.**

## Strateji C (tek aday) ayrıntısı
- Walk-forward'da 5 parçanın 4'ü kârlı (+0,20 / +0,64 / +0,34 / +0,80), son parça −0,92 (6 işlem).
- 9 parametre kombinasyonunun **hepsi** artıda (+0,06 … +0,17R) → parametreye hassas değil.
- Tüm stres senaryolarında artıda kalıyor (spread ×2 + kayma ×3: +0,07R).
- Ama sadece 49 walk-forward işlemi, t = 1,29 (istatistiksel olarak anlamlı değil); veri yalnızca ~12 ay (M5 sınırı).
- Rejim: RANGING (+0,35R, 37 işlem) ve HIGH_VOLATILITY (+0,44R, 34) iyi; TRENDING (−0,01R, 38) ve UNCERTAIN (−0,48R, 19) kötü — örneklemler çok küçük.

## Diğer bulgular
- A, B, E, H: büyük örneklem, tutarlı biçimde negatif; parametre seçimi sonucu kurtarmıyor (0/9 pozitif).
- Tüm stratejiler daha yüksek maliyette kötüleşiyor; maliyet hassasiyeti en yüksek olanlar B ve E (kısa stoplar).
- Monte Carlo: A, B, E, H için kâr olasılığı %1–7.

## Sınırlamalar
Faz 3'teki ile aynı (OHLC, swap bugünkü oranlarla, kısa M5/M15 geçmişi). Walk-forward'da her parça kendi
10.000 $ ile başlıyor; R ölçüleri bundan etkilenmez.
