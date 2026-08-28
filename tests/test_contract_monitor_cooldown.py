"""108 cooldown: YAML cooldown_hours vs accumulated (trigger, symbol)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
SPEC_PATH = PROJECT_ROOT / "scripts" / "108_contract_monitor.py"
HOUR_MS = 3_600_000
T0 = 1_700_000_000_000


def _load():
    spec = importlib.util.spec_from_file_location("monitor_cd", SPEC_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_in_cooldown_same_symbol_within_window():
    m = _load()
    prior = pd.DataFrame({
        "trigger": ["cvd_bear_divergence"],
        "symbol": ["ONDOUSDT"],
        "timestamp_ms": [T0],
    })
    assert m.in_cooldown(prior, "cvd_bear_divergence", "ONDOUSDT", T0 + 12 * HOUR_MS, 48)
    assert not m.in_cooldown(prior, "cvd_bear_divergence", "ONDOUSDT", T0 + 49 * HOUR_MS, 48)


def test_in_cooldown_other_trigger_or_symbol_free():
    m = _load()
    prior = pd.DataFrame({
        "trigger": ["cvd_bear_divergence"],
        "symbol": ["ONDOUSDT"],
        "timestamp_ms": [T0],
    })
    assert not m.in_cooldown(prior, "wash_cvd", "ONDOUSDT", T0 + HOUR_MS, 72)
    assert not m.in_cooldown(prior, "cvd_bear_divergence", "ADAUSDT", T0 + HOUR_MS, 48)


def test_in_cooldown_same_ts_is_duplicate():
    m = _load()
    prior = pd.DataFrame({
        "trigger": ["wash_cvd"],
        "symbol": ["AAAUSDT"],
        "timestamp_ms": [T0],
    })
    assert m.in_cooldown(prior, "wash_cvd", "AAAUSDT", T0, 72)


def test_load_universe_skips_disabled_pull_symbols():
    m = _load()
    syms = set(m.load_universe_symbols())
    assert "NVDAUSDT" not in syms
    assert "TSLAUSDT" not in syms
    assert "XAUUSDT" not in syms
    assert "DOGEUSDT" in syms
    assert "BTCUSDT" not in syms  # benchmark 不进山寨扫描池


def test_in_cooldown_empty_or_zero_hours():
    m = _load()
    empty = pd.DataFrame(columns=["trigger", "symbol", "timestamp_ms"])
    assert not m.in_cooldown(empty, "wash_cvd", "X", T0, 72)
    prior = pd.DataFrame({"trigger": ["wash_cvd"], "symbol": ["X"], "timestamp_ms": [T0]})
    assert not m.in_cooldown(prior, "wash_cvd", "X", T0, 0)
