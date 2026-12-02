import numpy as np
import pandas as pd
import pytest

from research import walk_forward as W
from research.monte_carlo import bootstrap


def test_unit_edges_cover_span():
    e = W.unit_edges(pd.Timestamp("2020-01-01"), pd.Timestamp("2020-01-09"), 8)
    assert len(e) == 9 and e[0] == pd.Timestamp("2020-01-01") and e[-1] == pd.Timestamp("2020-01-09")


def _tr(r):
    return [{"r": x, "pnl": x * 50} for x in r]


def test_walk_forward_picks_best_in_sample_and_reports_next_unit(monkeypatch):
    edges = W.unit_edges(pd.Timestamp("2020-01-01"), pd.Timestamp("2020-01-09"), 8)
    good = {"params": {"a": 1}, "units": [_tr([1.0] * 25)] * 3 + [_tr([0.5] * 10)] * 5, "sigs": [], "exits": (None, None)}
    bad = {"params": {"a": 2}, "units": [_tr([-1.0] * 25)] * 3 + [_tr([9.0] * 10)] * 5, "sigs": [], "exits": (None, None)}
    monkeypatch.setattr(W, "run", lambda *a, **k: {"trades": []})   # stress rerun not needed here
    res = W.walk_forward("X", {"H1": None}, "H1", [good, bad], edges,
                         {"is_units": 3, "min_is_trades": 20}, {"a": 1}, None)
    assert res["folds"][0]["params"] == {"a": 1}            # chosen on units 0-2 (bad looked bad there)
    assert res["folds"][0]["avg_r"] == pytest.approx(0.5)   # OOS = unit 3 of the chosen combo
    # later folds: "bad" has the higher in-sample R (9.0 in units 3+) and gets picked
    assert res["folds"][-1]["params"] == {"a": 2}


def test_monte_carlo_is_deterministic_and_sane():
    r = [2.0, -1.0, -1.0] * 50
    a, b = bootstrap(r, sims=500, seed=1), bootstrap(r, sims=500, seed=1)
    assert a == b and a["final_return_pct"]["p5"] <= a["final_return_pct"]["p50"] <= a["final_return_pct"]["p95"]
    assert bootstrap([-1.0] * 50, sims=100)["prob_loss_pct"] == 100.0
