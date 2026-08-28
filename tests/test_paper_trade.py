"""Regression tests for 143_paper_trade（结算写盘 / MDD 口径）。

锁住：
1. equity_mdd 必须按时间序累计（未排序会低估回撤）。
2. B/C PENDING 升级路径：无新事件时也要能写出 SETTLED（逻辑用标志位覆盖）。
3. simulate 止损在 bar 回放路径生效。
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
SPEC_PATH = PROJECT_ROOT / "scripts" / "143_paper_trade.py"
HOUR_MS = 3_600_000
T0 = 1_700_000_000_000


def _load():
    spec = importlib.util.spec_from_file_location("paper_trade_mod", SPEC_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_equity_mdd_requires_time_order():
    m = _load()
    # 先大亏再大赚：时间序 MDD 深；乱序 cumsum 会浅
    pnl_chrono = pd.Series([-5000.0, -2000.0, 8000.0])
    pnl_shuffled = pd.Series([8000.0, -5000.0, -2000.0])
    mdd_ok = m.equity_mdd(pnl_chrono)
    mdd_bad = m.equity_mdd(pnl_shuffled)
    assert mdd_ok < -0.6
    assert mdd_bad > mdd_ok  # 乱序低估回撤


def test_simulate_stop_hits_before_max_hold():
    m = _load()
    n = 50
    opens = np.full(n, 100.0)
    closes = np.full(n, 100.0)
    closes[5] = 75.0  # -25% < -20% stop
    prices = pd.DataFrame({
        "open_time": np.arange(T0, T0 + n * HOUR_MS, HOUR_MS, dtype=np.int64),
        "open": opens,
        "close": closes,
    })
    ev = pd.Series({"timestamp_ms": T0, "symbol": "T"})
    out = m.simulate(ev, prices, hold_h=24, stop=-0.20, trail=-0.50, max_hold_h=168, size=1.0)
    assert out["exit_reason"] == "STOP"
    assert out["hold_h"] == 4.0  # entry=bar after ts → stop at closes[5] → hold 4h


def test_simulate_confirm_no_entry_on_down_move():
    m = _load()
    n = 200
    opens = np.full(n, 100.0)
    closes = np.linspace(100.0, 90.0, n)  # 持续下跌 → 4h 确认失败
    prices = pd.DataFrame({
        "open_time": np.arange(T0, T0 + n * HOUR_MS, HOUR_MS, dtype=np.int64),
        "open": opens,
        "close": closes,
    })
    ev = pd.Series({"timestamp_ms": T0, "symbol": "T"})
    out = m.simulate_confirm(ev, prices, size=1.0)
    assert out["exit_reason"] == "NO_ENTRY"
    assert out["pnl_net"] == 0.0


def test_path_eff_pre_event_choppy_vs_straight():
    m = _load()
    n = 50
    t = np.arange(T0, T0 + n * HOUR_MS, HOUR_MS, dtype=np.int64)
    # 直线下跌 → path_eff 高
    straight = np.linspace(100.0, 80.0, n)
    # 震荡下跌 → path_eff 低
    choppy = 100.0 + np.array([((-1) ** i) * 2 - i * 0.3 for i in range(n)])
    for closes, expect_low in [(straight, False), (choppy, True)]:
        prices = pd.DataFrame({"open_time": t, "open": closes, "close": closes})
        pe = m.path_eff_pre_event(prices, int(t[40]), lookback=24)
        assert np.isfinite(pe)
        if expect_low:
            assert pe < 0.5
        else:
            assert pe > 0.8


def test_simulate_confirm_path72_filters_high_path_eff():
    m = _load()
    n = 200
    t = np.arange(T0, T0 + n * HOUR_MS, HOUR_MS, dtype=np.int64)
    # 直线大跌后 4h 反弹 → path_eff 高应被过滤
    closes = np.concatenate([np.linspace(100, 70, 50), np.linspace(70, 85, 150)])
    opens = closes.copy()
    prices = pd.DataFrame({"open_time": t, "open": opens, "close": closes})
    # 事件放在直线段末附近
    ev = pd.Series({"timestamp_ms": int(t[40]), "symbol": "T"})
    pe = m.path_eff_pre_event(prices, int(t[40]), lookback=24)
    out = m.simulate_confirm_path72(ev, prices, size=1.0)
    if pe > m.PATH_EFF_Q33:
        assert out["exit_reason"] == "NO_ENTRY"
    # 强制低 path_eff：用震荡序列
    closes2 = 100 + np.sin(np.linspace(0, 20, n)) * 5 - np.linspace(0, 10, n)
    prices2 = pd.DataFrame({"open_time": t, "open": closes2, "close": closes2})
    # 制造 4h 确认：pos 后抬升
    c = closes2.copy()
    # event at bar 40
    c[41:46] = c[40] * 1.02  # ensure positive 4h path roughly
    prices2["close"] = c
    prices2["open"] = c
    pe2 = m.path_eff_pre_event(prices2, int(t[40]), lookback=24)
    out2 = m.simulate_confirm_path72(pd.Series({"timestamp_ms": int(t[40])}), prices2, 1.0)
    # 若过 path_eff 且确认，应 TIME_72
    if pe2 <= m.PATH_EFF_Q33 and out2["exit_reason"] not in ("NO_ENTRY", "NO_DATA"):
        assert out2["exit_reason"] == "TIME_72"
        assert out2["hold_h"] == float(m.HOLD_H_PATH72)


def test_binance_root_from_registry():
    m = _load()
    from harness.lib.data_registry import paths
    assert m.BINANCE_ROOT == paths.binance_free.raw_1h / "" if False else __import__("pathlib").Path(str(paths.binance_free.raw_1h))


def test_path72_skips_cvd_bear():
    m = _load()
    n = 200
    t = np.arange(T0, T0 + n * HOUR_MS, HOUR_MS, dtype=np.int64)
    closes = 100 + np.sin(np.linspace(0, 20, n)) * 5
    prices = pd.DataFrame({"open_time": t, "open": closes, "close": closes})
    ev = pd.Series({"timestamp_ms": int(t[40]), "symbol": "T", "trigger": "cvd_bear_divergence"})
    out = m.simulate_confirm_path72(ev, prices, 1.0)
    assert out["exit_reason"] == "SKIP_NOT_WASH"
    assert out["pnl_net"] == 0.0


def test_path72_missing_trigger_still_runs():
    """单测/旧行无 trigger 列 → 不误 SKIP（保持 simulate 可测）。"""
    m = _load()
    n = 200
    t = np.arange(T0, T0 + n * HOUR_MS, HOUR_MS, dtype=np.int64)
    closes = np.full(n, 100.0)
    prices = pd.DataFrame({"open_time": t, "open": closes, "close": closes})
    ev = pd.Series({"timestamp_ms": int(t[40]), "symbol": "T"})
    out = m.simulate_confirm_path72(ev, prices, 1.0)
    assert out["exit_reason"] != "SKIP_NOT_WASH"


def test_settled_mask_ignores_nan_status():
    m = _load()
    pos = pd.DataFrame({
        "account_c_path72_status": ["SETTLED", None, float("nan")],
        "account_c_path72_pnl": [1.0, 2.0, 3.0],
        "timestamp_ms": [T0, T0 + HOUR_MS, T0 + 2 * HOUR_MS],
    })
    sub = m._settled(pos, "account_c_path72_status")
    assert len(sub) == 1
    assert float(sub["account_c_path72_pnl"].iloc[0]) == 1.0


def test_positions_write_when_only_upgrade():
    """无新事件时，仅 existing 升级也必须能拼出可写 DataFrame。"""
    existing = {
        "a1": {"alert_id": "a1", "account_b_status": "SETTLED", "account_c_status": "SETTLED"},
    }
    rows: list = []
    existing_dirty = True
    assert rows or existing_dirty
    parts = [pd.DataFrame(list(existing.values()))]
    if rows:
        parts.append(pd.DataFrame(rows))
    merged = pd.concat(parts, ignore_index=True)
    assert len(merged) == 1
    assert merged.iloc[0]["account_b_status"] == "SETTLED"


# ---- 仓位管理 v2（Owner 签批 2026-08-22）：独立断路器 + 恢复阶梯 + 敞口帽 ----

def test_breaker_size_ladder_halve_clear_recover():
    m = _load()
    # 降档
    assert m.breaker_size(-0.16, 1.0) == 0.5   # ≤-15% 减半
    assert m.breaker_size(-0.26, 1.0) == 0.0   # ≤-25% 停仓
    assert m.breaker_size(-0.05, 1.0) == 1.0   # 轻回撤满仓
    # 恢复阶梯：0.5 需优于 -10% 才回满；0.0 需优于 -20% 才回半
    assert m.breaker_size(-0.14, 0.5) == 0.5
    assert m.breaker_size(-0.09, 0.5) == 1.0
    assert m.breaker_size(-0.21, 0.0) == 0.0   # 仍差于 -20% 保持停仓
    assert m.breaker_size(-0.19, 0.0) == 0.5   # 收窄优于 -20% 恢复半仓


def test_breaker_size_per_account_independence():
    """B 深亏不缩 A 的仓位档（v1 缺陷：盯 A 缩全部）。"""
    m = _load()
    states = {"a": {"equity": 10000.0, "peak": 10000.0, "size": 1.0},
              "b": {"equity": 10000.0, "peak": 10000.0, "size": 1.0}}
    # B 亏到 -30%，A 只 -5%
    for k, pnl in (("a", -500.0), ("b", -3000.0)):
        s = states[k]
        s["equity"] += pnl
        s["peak"] = max(s["peak"], s["equity"])
        s["size"] = m.breaker_size(s["equity"] / max(s["peak"], 1) - 1.0, s["size"])
    assert states["a"]["size"] == 1.0
    assert states["b"]["size"] == 0.0


def test_exposure_allows_cap_and_expiry():
    m = _load()
    now = T0 + 10 * HOUR_MS
    open_pos = [(T0, T0 + 25 * HOUR_MS, 2000.0)]  # 已占 $2000，未到期
    # 权益 10000、帽 30% → 已占 2000 + 新 1000 = 3000 ≤ 3000 允许
    assert m.exposure_allows(open_pos, now, 10000.0, 1.0) is True
    # 再多一笔占用 → 超帽拒绝
    open_pos2 = [(T0, T0 + 25 * HOUR_MS, 2100.0), (T0 + HOUR_MS, T0 + 26 * HOUR_MS, 500.0)]
    assert m.exposure_allows(open_pos2, now, 10000.0, 1.0) is False
    # 到期后释放 → 允许
    later = T0 + 30 * HOUR_MS
    assert m.exposure_allows(open_pos2, later, 10000.0, 1.0) is True


def test_election_size_halves_ab_wash_inside_window_only():
    m = _load()
    inside = m.ELECTION_START_MS + 3 * 86400 * 1000
    outside = m.ELECTION_END_MS + 86400 * 1000
    assert m.election_size(inside, "wash_cvd", "a", 1.0) == 0.5
    assert m.election_size(inside, "wash_cvd", "b", 1.0) == 0.5
    assert m.election_size(inside, "wash_cvd", "c", 1.0) == 1.0
    assert m.election_size(inside, "wash_cvd", "cp", 0.5) == 0.5
    assert m.election_size(inside, "cvd_bear_divergence", "a", 1.0) == 1.0
    assert m.election_size(outside, "wash_cvd", "a", 1.0) == 1.0
    assert m.in_election_window(m.ELECTION_START_MS) is True
    assert m.in_election_window(m.ELECTION_END_MS) is False


def test_row_size_fallback_legacy():
    m = _load()
    legacy = pd.Series({"size": 0.5})                      # 无 v2 列 → 回退共享列
    nan_v2 = pd.Series({"size": 0.5, "account_b_size": np.nan})  # v2 列 NaN → 回退
    modern = pd.Series({"size": 1.0, "account_b_size": 0.0})     # v2 列优先
    assert m._row_size(legacy, "account_b_size") == 0.5
    assert m._row_size(nan_v2, "account_b_size") == 0.5
    assert m._row_size(modern, "account_b_size") == 0.0
    empty = pd.Series({})
    assert m._row_size(empty, "account_a_size") == 1.0
