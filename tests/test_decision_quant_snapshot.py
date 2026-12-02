from __future__ import annotations

import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _load_mod():
    spec = importlib.util.spec_from_file_location(
        "decision_quant_snapshot",
        PROJECT_ROOT / "scripts" / "decision_quant_snapshot.py",
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_1h_kline(path: Path, prices: np.ndarray, qv_per_bar: float, start_dt: datetime) -> None:
    n = len(prices)
    ts = np.array([int((start_dt + timedelta(hours=i)).timestamp() * 1000) for i in range(n)], dtype=np.int64)
    df = pd.DataFrame(
        {
            "open_time": ts,
            "open": prices,
            "high": prices * 1.005,
            "low": prices * 0.995,
            "close": prices,
            "quote_volume": np.full(n, qv_per_bar, dtype=float),
            "taker_buy_quote_vol": np.full(n, qv_per_bar * 0.5, dtype=float),
        }
    )
    df.to_parquet(path, index=False)


def _write_macro(path: Path, values: np.ndarray, end_day: str) -> None:
    idx = pd.date_range(end=end_day, periods=len(values), freq="D")
    pd.DataFrame({"close": values}, index=idx).to_parquet(path)


def test_quant_snapshot_no_vix_synth_fallback_and_gold_vix_gate(tmp_path: Path):
    m = _load_mod()
    bn_dir = tmp_path / "klines"
    macro_dir = tmp_path / "macro"
    proc_dir = tmp_path / "proc"
    cfg_dir = tmp_path / "cfg"
    for d in (bn_dir, macro_dir, proc_dir, cfg_dir):
        d.mkdir(parents=True)
    (cfg_dir / "universe.json").write_text('{"symbols":[],"disabled_pull_symbols":[]}', encoding="utf-8")

    as_of = datetime(2026, 11, 21, 10, 0, tzinfo=timezone.utc)
    n_hours = 24 * 140
    start_dt = as_of - timedelta(hours=n_hours)

    # BTC 处于明显跌破 MA50 熊市状态（前面高后面低）
    btc_px = np.concatenate([np.full(n_hours - 300, 90000.0), np.linspace(90000.0, 58000.0, 300)])
    _write_1h_kline(bn_dir / "BTCUSDT.parquet", btc_px, 50_000_000.0, start_dt)
    _write_1h_kline(bn_dir / "ETHUSDT.parquet", btc_px * 0.04, 20_000_000.0, start_dt)

    # 16 个高流动性山寨（相对 BTC 更弱）
    alt_px = np.concatenate([np.full(n_hours - 300, 100.0), np.linspace(100.0, 45.0, 300)])
    for i in range(16):
        _write_1h_kline(bn_dir / f"ALT{i}USDT.parquet", alt_px, 1_000_000.0, start_dt)

    # 写入新鲜宏观测：SP500 跌破 MA50，GOLD 站上 MA100，VIX_SYNTH=18
    _write_macro(macro_dir / "SP500.parquet", np.concatenate([np.full(130, 7500.0), np.full(20, 7000.0)]), "2026-11-20")
    _write_macro(macro_dir / "GOLD.parquet", np.concatenate([np.full(130, 3200.0), np.full(20, 3800.0)]), "2026-11-20")
    _write_macro(macro_dir / "VIX_SYNTH.parquet", np.full(150, 18.0), "2026-11-20")
    _write_macro(macro_dir / "US10Y.parquet", np.full(150, 4.9), "2026-11-20")
    _write_macro(macro_dir / "DXY.parquet", np.full(150, 36.0), "2026-11-20")
    _write_macro(macro_dir / "WTI.parquet", np.full(150, 88.0), "2026-11-20")

    e21_csv = tmp_path / "e21.csv"
    e21_csv.write_text("timestamp\n1795150800000\n", encoding="utf-8")
    otc_csv = tmp_path / "otc.csv"
    otc_csv.write_text("date,ts,premium_buy_bps,premium_sell_bps,usdcnh\n2026-11-21,2026-11-21T01:00:00+00:00,95.0,80.0,6.68\n", encoding="utf-8")

    # Case A: 真实 VIX.parquet 缺失，但 VIX_SYNTH 新鲜存在 -> S1 与 S2 必须为 UNAVAILABLE
    snap_no_vix = m.build_quant_snapshot(
        as_of=as_of, bn_kl_dir=bn_dir, macro_dir=macro_dir, processed_dir=proc_dir,
        e21_csv=e21_csv, otc_csv=otc_csv, config_dir=cfg_dir,
    )
    assert snap_no_vix["sleeves"]["S1"]["status"] == "UNAVAILABLE"
    assert snap_no_vix["sleeves"]["S1"]["baseline_weight"] is None
    assert snap_no_vix["sleeves"]["S2"]["status"] == "UNAVAILABLE"
    assert snap_no_vix["sleeves"]["S2"]["baseline_weight"] is None

    # Case B: VIX = 33.5 >= 30 -> S2 黄金必须清零 0.0，而 S3 配对熊市对冲正常激活
    _write_macro(macro_dir / "VIX.parquet", np.full(150, 33.5), "2026-11-20")
    snap_high_vix = m.build_quant_snapshot(
        as_of=as_of, bn_kl_dir=bn_dir, macro_dir=macro_dir, processed_dir=proc_dir,
        e21_csv=e21_csv, otc_csv=otc_csv, config_dir=cfg_dir,
    )
    assert snap_high_vix["status"] == "OK"
    assert snap_high_vix["sleeves"]["S2"]["baseline_weight"] == 0.0
    assert snap_high_vix["sleeves"]["S3"]["status"] == "ACTIVE"
    assert snap_high_vix["sleeves"]["S3"]["paired_legs"] == {
        "long_btc": 0.35,
        "short_liquid_alts": -0.30,
        "paired": True,
        "n_liquid_alts": 16,
    }
    assert snap_high_vix["sensors"]["e21_storm"]["sample_grade"] == "exploratory_lt30"

    # Case C: VIX = 24.0 < 30 -> S2 黄金打开至 0.40
    _write_macro(macro_dir / "VIX.parquet", np.full(150, 24.0), "2026-11-20")
    snap_ok_vix = m.build_quant_snapshot(
        as_of=as_of, bn_kl_dir=bn_dir, macro_dir=macro_dir, processed_dir=proc_dir,
        e21_csv=e21_csv, otc_csv=otc_csv, config_dir=cfg_dir,
    )
    assert snap_ok_vix["sleeves"]["S2"]["baseline_weight"] == 0.40
