"""Adaptive strategy engine: regime-aware selection and coordination of strategy signals.

  1. every enabled strategy generates signals on its primary timeframe
  2. each signal is tagged with the regime of the last CLOSED H1 bar at the signal close
  3. signals in regimes not allowed for that strategy are dropped
  4. pre-entry filters (spread, blocked session minutes, emergency stop) are applied
  5. conflicts: opposite directions whose signal bars close at the same time -> both dropped;
     same direction -> the higher-priority strategy (lower number) is kept
The backtest engine / live loop then enforce max one open position and the risk locks.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from config import settings
from market_regime.detector import detect
from risk.risk_manager import entry_block_reason
from strategies.base_strategy import TF_MIN, Signal
from strategies.registry import build

log = logging.getLogger(__name__)
CONFIG_PATH = Path(settings.ROOT) / "config" / "adaptive.yaml"


def load_config() -> dict:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


class AdaptiveEngine:
    def __init__(self, cfg: dict | None = None, root: Path | None = None):
        self.cfg = cfg or load_config()
        self.root = Path(root or settings.ROOT)
        self.strategies = {n: build(n) for n, c in self.cfg["strategies"].items() if c.get("enabled")}
        self.stats: dict = {}

    def regimes(self, h1: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        return pd.to_datetime(h1["close_time"]).to_numpy(), detect(h1).to_numpy()

    def generate(self, data: dict[str, pd.DataFrame]) -> list[Signal]:
        close_t, labels = self.regimes(data["H1"])
        filters = self.cfg.get("filters", {})
        cands, drops = [], {"regime": 0, "spread": 0, "session": 0, "emergency_stop": 0, "conflict": 0}
        for name, st in self.strategies.items():
            scfg = self.cfg["strategies"][name]
            prim = data[st.primary_tf]
            for s in st.generate(data):
                known = pd.Timestamp(s.time) + pd.Timedelta(minutes=TF_MIN[st.primary_tf])
                k = np.searchsorted(close_t, np.datetime64(known), side="right") - 1
                regime = labels[k] if k >= 0 else "UNCERTAIN"
                if regime not in scfg["regimes"]:
                    drops["regime"] += 1
                    continue
                why = entry_block_reason(float(prim["spread"].iat[s.idx]), int(prim["ny_min"].iat[s.idx]), filters, self.root)
                if why:
                    drops[why] += 1
                    continue
                s.meta = {**s.meta, "regime": regime, "priority": scfg["priority"], "known_at": known}
                cands.append(s)
        out = []
        by_time: dict = {}
        for s in cands:
            by_time.setdefault(s.meta["known_at"], []).append(s)
        for known in sorted(by_time):
            group = by_time[known]
            if len({s.direction for s in group}) > 1:
                drops["conflict"] += len(group)
                continue
            out.append(min(group, key=lambda s: s.meta["priority"]))
        self.stats = drops
        return out

    def exit_flags(self, data: dict[str, pd.DataFrame]):
        """Dynamic exits of the (single) enabled primary strategy; combined OR if several share a timeframe."""
        n = len(data[self.primary_tf])
        el, es = np.zeros(n, bool), np.zeros(n, bool)
        for st in self.strategies.values():
            if st.primary_tf == self.primary_tf:
                a, b = st.exit_flags(data)
                el |= a
                es |= b
        return el, es

    @property
    def primary_tf(self) -> str:
        tfs = {st.primary_tf for st in self.strategies.values()}
        if len(tfs) != 1:
            raise ValueError(f"enabled strategies use several timeframes {tfs}; run them on a common clock")
        return tfs.pop()
