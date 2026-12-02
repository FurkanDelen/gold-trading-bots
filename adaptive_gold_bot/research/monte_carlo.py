"""Monte Carlo on the trade sequence: bootstrap the R multiples (with replacement) and
compound at a fixed risk per trade. Shows how much luck the order of trades can contribute."""
from __future__ import annotations

import numpy as np


def bootstrap(r: list[float], risk_pct: float = 0.5, sims: int = 5000, seed: int = 42) -> dict:
    r = np.asarray(r, float)
    if len(r) < 10:
        return {"trades": int(len(r)), "note": "too few trades"}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(r), size=(sims, len(r)))
    growth = 1 + risk_pct / 100 * r[idx]
    eq = np.cumprod(growth, axis=1)
    peak = np.maximum.accumulate(np.concatenate([np.ones((sims, 1)), eq], axis=1), axis=1)[:, 1:]
    dd = ((peak - eq) / peak).max(axis=1) * 100
    final = (eq[:, -1] - 1) * 100
    return {"trades": int(len(r)), "sims": sims,
            "final_return_pct": {"p5": round(float(np.percentile(final, 5)), 2), "p50": round(float(np.median(final)), 2),
                                 "p95": round(float(np.percentile(final, 95)), 2)},
            "max_dd_pct": {"p50": round(float(np.median(dd)), 2), "p95": round(float(np.percentile(dd, 95)), 2)},
            "prob_loss_pct": round(float((final < 0).mean() * 100), 1)}
