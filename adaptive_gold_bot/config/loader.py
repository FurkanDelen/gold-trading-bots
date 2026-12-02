"""Load strategies.yaml."""
from __future__ import annotations

from pathlib import Path

import yaml

_PATH = Path(__file__).with_name("strategies.yaml")


def strategy_params(name: str | None = None) -> dict:
    cfg = yaml.safe_load(_PATH.read_text(encoding="utf-8"))
    return cfg if name is None else dict(cfg[name])
