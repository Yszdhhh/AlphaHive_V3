#!/usr/bin/env python3
"""四袖全天候量化基线、传感器快照与 6.4 年回测回执生成器（只读，零交易执行）。

遵循 PROJECT_CONSTITUTION.md：
  - 严格因果：仅使用已收盘历史 bar 与真实持久化的宏观数据水位线；
  - 诚实边界：禁止用 VIX_SYNTH 替代缺失或过期的真实 FRED VIX，缺失即标 UNAVAILABLE；
  - 只读产出：不触碰任何下单路径，不启停任何已停用的旧策略计划任务。

四袖定义（与 2020-07-01 ~ 2026-11-21 全周期含 167+ 下架币实测一致）：
  - S1 核心趋势 (BTC): BTC > MA50 & BTC > MA120，目标年化波幅 35%（VIX > 30 减半，0.20 调仓缓冲）
  - S2 黄金避险 (GOLD): BTC < MA50 & GOLD > MA100 & VIX < 30 -> 0.40 黄金（VIX >= 30 流动性危机强制清零）
  - S3 熊市对冲篮子: n_liq_alts >= 15 & BTC < MA50 & 液态山寨/BTC < MA50 & (SP500 < MA50 or VIX > 20)
        -> 配对腿 +0.35 BTC / -0.30 液态山寨等权篮子（>= $10M/d，7d 调仓检查，绝不单腿拆开）
  - S4 超跌反弹短打 (E33+E32): qv24 >= $10M 液态山寨在 72h 持仓窗内命中 wash_cvd + 4h 反弹确认
        + path_eff <= 0.3189 + 孤立事件(±2h <= 2 币)，每笔 0.05 名义权重，最多 3 笔（上限 0.15）
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=RuntimeWarning)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from harness.lib.data_registry import paths  # noqa: E402

HOUR_MS = 3_600_000
MACRO_STALE_DAYS = 7
KLINE_STALE_HOURS = 12
LIQUID_ALT_FLOOR_USD = 10_000_000.0
E33_PATH_EFF_MAX = 0.3189
COST_LEG = 0.0027
COST_RT = COST_LEG * 2.0
FUNDING_DRAG_ANNUAL = 0.035

DEFAULT_STOCK_COMMOD: frozenset[str] = frozenset(
    {
        "XAUUSDT",
        "XAGUSDT",
        "BZUSDT",
        "MUUSDT",
        "SNDKUSDT",
        "NVDAUSDT",
        "INTCUSDT",
        "CRCLUSDT",
        "TSLAUSDT",
        "SPCXUSDT",
        "MSTRUSDT",
        "COINUSDT",
        "HOODUSDT",
        "AMZNUSDT",
        "GOOGLUSDT",
        "AAPLUSDT",
        "MSFTUSDT",
        "METAUSDT",
    }
)


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _load_stock_commod(config_dir: Path | None = None) -> set[str]:
    out = set(DEFAULT_STOCK_COMMOD)
    cfg = (config_dir or (PROJECT_ROOT / "config")) / "universe.json"
    if cfg.exists():
        try:
            d = json.loads(cfg.read_text(encoding="utf-8"))
            out |= set(d.get("disabled_pull_symbols") or [])
        except Exception:
            pass
    return out


def _read_macro_series(
    name: str,
    *,
    macro_dir: Path,
    processed_dir: Path,
    as_of_day: pd.Timestamp | None = None,
) -> pd.Series:
    candidates = [
        macro_dir / f"{name}.parquet",
        processed_dir / f"macro_{name}.parquet",
    ]
    for p in candidates:
        if not p.exists():
            continue
        try:
            df = pd.read_parquet(p)
        except Exception:
            continue
        if df.empty:
            continue
        if "date" in df.columns:
            idx = pd.to_datetime(df["date"], errors="coerce")
        elif isinstance(df.index, pd.DatetimeIndex):
            idx = df.index
        else:
            try:
                idx = pd.to_datetime(df.index, errors="coerce")
            except Exception:
                continue
        vcol = "close" if "close" in df.columns else ("value" if "value" in df.columns else df.columns[-1])
        vals = pd.to_numeric(df[vcol], errors="coerce").to_numpy(dtype=float)
        idx_norm = pd.DatetimeIndex(idx).tz_localize(None).normalize()
        s = pd.Series(vals, index=idx_norm).dropna().sort_index()
        s = s[~s.index.duplicated(keep="last")]
        if as_of_day is not None:
            s = s.loc[:as_of_day]
        if not s.empty:
            return s
    return pd.Series(dtype="float64")


def _load_macro_watermarks(
    *,
    as_of_utc: datetime,
    macro_dir: Path,
    processed_dir: Path,
) -> tuple[dict[str, pd.Series], dict[str, dict[str, Any]]]:
    as_of_day = pd.Timestamp(as_of_utc.astimezone(timezone.utc).date())
    names = ("SP500", "VIX", "VIX_SYNTH", "US10Y", "DXY", "GOLD", "WTI")
    series_map: dict[str, pd.Series] = {}
    meta_map: dict[str, dict[str, Any]] = {}
    for nm in names:
        s = _read_macro_series(nm, macro_dir=macro_dir, processed_dir=processed_dir, as_of_day=as_of_day)
        series_map[nm] = s
        if s.empty:
            meta_map[nm] = {"status": "MISSING", "last_date": None, "last_value": None, "stale_days": None}
        else:
            last_dt = pd.Timestamp(s.index[-1])
            stale_days = int((as_of_day - last_dt).days)
            meta_map[nm] = {
                "status": "STALE" if stale_days > MACRO_STALE_DAYS else "OK",
                "last_date": last_dt.strftime("%Y-%m-%d"),
                "last_value": round(float(s.iloc[-1]), 4),
                "stale_days": stale_days,
            }
    return series_map, meta_map


def _load_1h_panel_to_daily(
    folder: Path,
    *,
    exclude: set[str],
    cutoff_ms: int | None = None,
    min_days: int = 90,
) -> tuple[dict[str, pd.Series], dict[str, pd.Series], dict[str, Any]]:
    px_dict: dict[str, pd.Series] = {}
    qv_dict: dict[str, pd.Series] = {}
    btc_meta: dict[str, Any] = {"max_open_time_ms": None, "last_price": None}
    if not folder.exists():
        return px_dict, qv_dict, btc_meta

    for p in sorted(folder.glob("*.parquet")):
        sym = p.stem
        if sym in exclude or not sym.endswith("USDT"):
            continue
        try:
            df = pd.read_parquet(p)
        except Exception:
            continue
        ccol = "close" if "close" in df.columns else ("c" if "c" in df.columns else None)
        if ccol is None:
            continue
        tcol = "open_time" if "open_time" in df.columns else ("t" if "t" in df.columns else df.columns[0])
        ts_raw = pd.to_numeric(df[tcol], errors="coerce")
        valid = ts_raw.notna()
        if not valid.any():
            continue
        ts_vals = ts_raw[valid].to_numpy(dtype=float)
        scale_us = float(np.nanmax(ts_vals)) > 1e14
        ts_ms = (ts_vals / 1000.0 if scale_us else ts_vals).astype(np.int64)
        c_vals = pd.to_numeric(df.loc[valid, ccol], errors="coerce").to_numpy(dtype=float)

        if cutoff_ms is not None:
            mask = ts_ms <= cutoff_ms
            ts_ms = ts_ms[mask]
            c_vals = c_vals[mask]
        if len(ts_ms) == 0:
            continue

        order = np.argsort(ts_ms)
        ts_ms = ts_ms[order]
        c_vals = c_vals[order]

        if sym == "BTCUSDT":
            finite_idx = np.flatnonzero(np.isfinite(c_vals))
            if len(finite_idx):
                li = int(finite_idx[-1])
                btc_meta["max_open_time_ms"] = int(ts_ms[li])
                btc_meta["last_price"] = float(c_vals[li])

        dt = pd.DatetimeIndex(pd.to_datetime(ts_ms, unit="ms", utc=True)).tz_localize(None)
        sc = pd.Series(c_vals, index=dt).dropna()
        sc = sc[~sc.index.duplicated(keep="last")].resample("1D").last().dropna()
        if len(sc) < min_days:
            continue
        px_dict[sym] = sc

        qcol = "quote_volume" if "quote_volume" in df.columns else ("qv" if "qv" in df.columns else None)
        if qcol is not None:
            qv_vals = pd.to_numeric(df.loc[valid, qcol], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            if cutoff_ms is not None:
                qv_vals = qv_vals[mask]
            qv_vals = qv_vals[order]
            sq = pd.Series(qv_vals, index=dt)
            sq = sq[~sq.index.duplicated(keep="last")].resample("1D").sum()
            qv_dict[sym] = sq

    return px_dict, qv_dict, btc_meta


def _buffer_weights(w: pd.Series, tol: float = 0.20) -> pd.Series:
    out = np.zeros(len(w), dtype=float)
    cur = 0.0
    for i, v in enumerate(w.fillna(0.0).to_numpy(dtype=float)):
        if abs(v - cur) >= tol or (v == 0.0 and cur != 0.0):
            cur = round(v * 4.0) / 4.0
        out[i] = cur
    return pd.Series(out, index=w.index)


def _scan_s4_events(
    bn_kl_dir: Path,
    *,
    exclude: set[str],
    cutoff_ms: int,
    since_ms: int | None = None,
) -> list[dict[str, Any]]:
    """严格因果扫描 E33+E32 孤立慢洗 4h 确认反弹事件。

    返回满足 conf4 + path_eff <= 0.3189 + qv24 >= $10M + isolated(<=2) 的事件列表。
    """
    if not bn_kl_dir.exists():
        return []
    raw_cands: list[dict[str, Any]] = []
    for p in sorted(bn_kl_dir.glob("*.parquet")):
        sym = p.stem
        if sym in exclude or sym == "BTCUSDT" or not sym.endswith("USDT"):
            continue
        try:
            df = pd.read_parquet(p)
        except Exception:
            continue
        if "open_time" not in df.columns or "close" not in df.columns or "open" not in df.columns:
            continue
        df = df.sort_values("open_time").drop_duplicates("open_time").reset_index(drop=True)
        t = pd.to_numeric(df["open_time"], errors="coerce").to_numpy(dtype=np.int64)
        mask_c = t <= cutoff_ms
        if not mask_c.any():
            continue
        df = df.loc[mask_c].reset_index(drop=True)
        if len(df) < 900:
            continue

        t = pd.to_numeric(df["open_time"], errors="coerce").to_numpy(dtype=np.int64)
        c = pd.to_numeric(df["close"], errors="coerce").to_numpy(dtype=float)
        o = pd.to_numeric(df["open"], errors="coerce").to_numpy(dtype=float)
        qv = pd.to_numeric(df.get("quote_volume", pd.Series(0.0, index=df.index)), errors="coerce").fillna(0.0).to_numpy(dtype=float)
        tb_col = "taker_buy_quote_volume" if "taker_buy_quote_volume" in df.columns else (
            "taker_buy_quote_vol" if "taker_buy_quote_vol" in df.columns else None
        )
        tb = pd.to_numeric(df[tb_col], errors="coerce").fillna(0.0).to_numpy(dtype=float) if tb_col else np.zeros(len(df))

        sc = pd.Series(c)
        qv24_arr = pd.Series(qv).rolling(24).sum().to_numpy(dtype=float)
        ret24 = (sc.pct_change(24) * 100.0).to_numpy(dtype=float)
        pz = ((sc - sc.rolling(720, min_periods=360).mean()) / sc.rolling(720, min_periods=360).std()).to_numpy(dtype=float)
        cvd = pd.Series(np.cumsum(2.0 * tb - qv))
        cvdz = ((cvd - cvd.rolling(720, min_periods=360).mean()) / cvd.rolling(720, min_periods=360).std()).to_numpy(dtype=float)
        cvd_div = pz - cvdz
        fired = np.isfinite(pz) & np.isfinite(ret24) & ((pz < -2.0) | (ret24 < -8.0)) & np.isfinite(cvd_div) & (cvd_div > 2.0)

        last_ts = -(10**18)
        for i in np.flatnonzero(fired):
            ts_i = int(t[i])
            if ts_i - last_ts < 72 * HOUR_MS:
                continue
            last_ts = ts_i
            if since_ms is not None and ts_i < since_ms:
                continue
            # 确认 bar i+4 必须已完成，且尽量保留可执行的 i+5 开盘价
            if i + 4 >= len(c) or not np.isfinite(c[i]) or c[i] <= 0 or not np.isfinite(c[i + 4]):
                continue
            r4 = float(c[i + 4] / c[i] - 1.0)
            if r4 <= 0 or i < 24:
                continue
            seg = c[i - 24 : i + 1]
            if not np.isfinite(seg).all():
                continue
            denom = float(np.nansum(np.abs(np.diff(seg))))
            pe = abs(float(seg[-1] - seg[0])) / denom if denom > 1e-12 else float("nan")
            entry_px = float(o[i + 5]) if i + 5 < len(o) and np.isfinite(o[i + 5]) and o[i + 5] > 0 else float(c[i + 4])
            r72_exec = float((c[i + 77] / entry_px - 1.0) - COST_RT) if (i + 77 < len(c) and entry_px > 0) else None
            raw_cands.append(
                {
                    "symbol": sym,
                    "signal_ts_ms": ts_i,
                    "confirm_ts_ms": int(t[i + 4]),
                    "confirm_utc": datetime.fromtimestamp(int(t[i + 4]) / 1000.0, tz=timezone.utc).isoformat(),
                    "expire_ts_ms": int(t[i + 4]) + 72 * HOUR_MS,
                    "path_eff": round(float(pe), 4) if np.isfinite(pe) else None,
                    "qv24_usd": round(float(qv24_arr[i]), 2) if np.isfinite(qv24_arr[i]) else 0.0,
                    "r4_pct": round(r4 * 100.0, 2),
                    "entry_ref_px": round(entry_px, 6),
                    "r72_net54": round(float(np.clip(r72_exec, -0.30, 0.80)), 6) if r72_exec is not None else None,
                }
            )

    if not raw_cands:
        return []
    ts_all = np.array([e["signal_ts_ms"] for e in raw_cands], dtype=np.int64)
    qualified: list[dict[str, Any]] = []
    for ev in raw_cands:
        crowd = int(np.sum(np.abs(ts_all - ev["signal_ts_ms"]) <= 2 * HOUR_MS))
        ev["crowd_count"] = crowd
        pe = ev["path_eff"]
        if pe is not None and pe <= E33_PATH_EFF_MAX and ev["qv24_usd"] >= LIQUID_ALT_FLOOR_USD and crowd <= 2:
            qualified.append(ev)
    qualified.sort(key=lambda x: x["confirm_ts_ms"])
    return qualified


def _load_sensors(
    *,
    as_of_utc: datetime,
    e21_csv: Path,
    otc_csv: Path,
) -> dict[str, Any]:
    as_of_ms = int(as_of_utc.timestamp() * 1000)

    e21_info: dict[str, Any] = {
        "status": "UNAVAILABLE",
        "sample_grade": "exploratory_lt30",
        "n_forward": 0,
        "last_storm_utc": None,
        "hours_since_last": None,
        "recent_72h": False,
    }
    if e21_csv.exists():
        try:
            sdf = pd.read_csv(e21_csv)
            ts = pd.to_numeric(sdf.get("timestamp"), errors="coerce").dropna().astype(np.int64)
            ts = ts[ts <= as_of_ms].sort_values()
            if len(ts):
                last_ms = int(ts.iloc[-1])
                hrs = (as_of_ms - last_ms) / float(HOUR_MS)
                e21_info = {
                    "status": "OK",
                    "sample_grade": "exploratory_lt30",
                    "n_forward": int(len(ts)),
                    "last_storm_utc": datetime.fromtimestamp(last_ms / 1000.0, tz=timezone.utc).isoformat(),
                    "hours_since_last": round(hrs, 1),
                    "recent_72h": bool(hrs <= 72.0),
                }
        except Exception as exc:
            e21_info["error"] = str(exc)

    p7_info: dict[str, Any] = {
        "status": "UNAVAILABLE",
        "last_date": None,
        "last_ts": None,
        "stale_days": None,
        "premium_buy_bps": None,
        "premium_sell_bps": None,
        "usdcnh": None,
    }
    if otc_csv.exists():
        try:
            odf = pd.read_csv(otc_csv)
            if not odf.empty:
                odf["_dt"] = pd.to_datetime(odf.get("ts", odf.get("date")), errors="coerce", utc=True)
                odf = odf.dropna(subset=["_dt"])
                odf = odf[odf["_dt"] <= pd.Timestamp(as_of_utc)].sort_values("_dt")
                if not odf.empty:
                    row = odf.iloc[-1]
                    last_dt = pd.Timestamp(row["_dt"]).to_pydatetime()
                    stale_days = round((as_of_utc - last_dt).total_seconds() / 86400.0, 2)
                    buy_bps = pd.to_numeric(row.get("premium_buy_bps"), errors="coerce")
                    sell_bps = pd.to_numeric(row.get("premium_sell_bps"), errors="coerce")
                    usdcnh = pd.to_numeric(row.get("usdcnh"), errors="coerce")
                    p7_info = {
                        "status": "STALE" if stale_days > 3.0 else "OK",
                        "last_date": str(row.get("date") or last_dt.strftime("%Y-%m-%d")),
                        "last_ts": last_dt.isoformat(),
                        "stale_days": stale_days,
                        "premium_buy_bps": round(float(buy_bps), 2) if np.isfinite(buy_bps) else None,
                        "premium_sell_bps": round(float(sell_bps), 2) if np.isfinite(sell_bps) else None,
                        "usdcnh": round(float(usdcnh), 4) if np.isfinite(usdcnh) else None,
                    }
        except Exception as exc:
            p7_info["error"] = str(exc)

    return {"e21_storm": e21_info, "p7_otc": p7_info}


def build_quant_snapshot(
    *,
    as_of: datetime | None = None,
    bn_kl_dir: Path | None = None,
    macro_dir: Path | None = None,
    processed_dir: Path | None = None,
    e21_csv: Path | None = None,
    otc_csv: Path | None = None,
    config_dir: Path | None = None,
) -> dict[str, Any]:
    as_of_utc = (as_of or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cutoff_ms = int(as_of_utc.timestamp() * 1000)

    bn_dir = bn_kl_dir or (Path(str(paths.binance_free.raw_1h)) / "klines")
    m_dir = macro_dir or Path(str(paths.coinglass.macro))
    proc_dir = processed_dir or (PROJECT_ROOT / "data" / "processed")
    e21_path = e21_csv or (PROJECT_ROOT / "reports" / "e21_forward_storms.csv")
    otc_path = otc_csv or (PROJECT_ROOT / "data" / "otc_premium.csv")
    stock_commod = _load_stock_commod(config_dir)

    series_map, macro_meta = _load_macro_watermarks(
        as_of_utc=as_of_utc,
        macro_dir=m_dir,
        processed_dir=proc_dir,
    )
    px_dict, qv_dict, btc_meta = _load_1h_panel_to_daily(
        bn_dir,
        exclude=stock_commod,
        cutoff_ms=cutoff_ms,
        min_days=60,
    )

    kline_age_h: float | None = None
    kline_fresh = False
    if btc_meta["max_open_time_ms"] is not None:
        kline_age_h = round((cutoff_ms - int(btc_meta["max_open_time_ms"])) / float(HOUR_MS), 2)
        kline_fresh = kline_age_h <= KLINE_STALE_HOURS

    if not px_dict or "BTCUSDT" not in px_dict:
        return {
            "schema_version": "quant_snapshot.v1",
            "as_of_utc": as_of_utc.isoformat(),
            "status": "UNAVAILABLE",
            "reason": "BTCUSDT 行情缺失",
            "macro_watermarks": macro_meta,
            "sensors": _load_sensors(as_of_utc=as_of_utc, e21_csv=e21_path, otc_csv=otc_path),
            "sleeves": {},
        }

    px_df = pd.DataFrame(px_dict).sort_index()
    qv_df = pd.DataFrame(qv_dict).reindex(px_df.index).fillna(0.0)
    ret_df = px_df.pct_change().where(lambda x: (x > -0.95) & (x < 3.0))

    liq_mask = (qv_df.rolling(30, min_periods=15).median().shift(1) >= LIQUID_ALT_FLOOR_USD) & (
        px_df.notna().rolling(60).sum().shift(1) >= 60
    )
    for ms in ("BTCUSDT", "ETHUSDT"):
        if ms in liq_mask.columns:
            liq_mask[ms] = False

    n_liq_alts_today = int(liq_mask.iloc[-1].sum()) if len(liq_mask) else 0
    liq_alt_ew = ret_df.where(liq_mask).mean(axis=1).fillna(0.0)
    btc = px_df["BTCUSDT"].dropna()
    btc_ret = btc.pct_change().fillna(0.0)

    # 使用最新实时收盘补充当日 BTC（严格 <= as_of）
    btc_last = float(btc_meta["last_price"] or btc.iloc[-1])
    btc_ma50 = float(btc.rolling(50).mean().iloc[-1]) if len(btc) >= 50 else None
    btc_ma120 = float(btc.rolling(120).mean().iloc[-1]) if len(btc) >= 120 else None
    btc_ma200 = float(btc.rolling(200).mean().iloc[-1]) if len(btc) >= 200 else None
    btc_vol20 = float(btc_ret.rolling(20).std().iloc[-1] * np.sqrt(365.0)) if len(btc_ret) >= 20 else None

    vix_ok = macro_meta["VIX"]["status"] == "OK" and macro_meta["VIX"]["last_value"] is not None
    sp_ok = macro_meta["SP500"]["status"] == "OK" and len(series_map["SP500"]) >= 50
    gold_ok = macro_meta["GOLD"]["status"] == "OK" and len(series_map["GOLD"]) >= 100

    vix_val = float(macro_meta["VIX"]["last_value"]) if vix_ok else None
    gold_s = series_map["GOLD"]
    gold_last = float(gold_s.iloc[-1]) if not gold_s.empty else None
    gold_ma100 = float(gold_s.rolling(100).mean().iloc[-1]) if len(gold_s) >= 100 else None
    sp_s = series_map["SP500"]
    sp_last = float(sp_s.iloc[-1]) if not sp_s.empty else None
    sp_ma50 = float(sp_s.rolling(50).mean().iloc[-1]) if len(sp_s) >= 50 else None

    # --- S1: Core BTC Vol-Targeted Trend ---
    if not kline_fresh or not vix_ok or btc_ma50 is None or btc_ma120 is None or btc_vol20 is None:
        s1 = {
            "id": "S1",
            "label": "核心趋势 (BTC)",
            "status": "UNAVAILABLE",
            "baseline_weight": None,
            "max_weight": 1.1,
            "reason": "BTC 行情或真实 FRED VIX 缺失/过期（禁用 VIX_SYNTH 替代）",
        }
    else:
        btc_up = (btc_last > btc_ma50) and (btc_last > btc_ma120)
        vt = float(np.clip(0.35 / max(btc_vol20, 0.20), 0.30, 1.10))
        vdamp = 0.5 if vix_val > 30.0 else 1.0  # type: ignore[operator]
        w_s1 = round((vt * vdamp) * 4.0) / 4.0 if btc_up else 0.0
        s1 = {
            "id": "S1",
            "label": "核心趋势 (BTC)",
            "status": "ACTIVE" if w_s1 > 0 else "FLAT",
            "baseline_weight": round(w_s1, 4),
            "max_weight": 1.1,
            "signals": {
                "btc_above_ma50": bool(btc_last > btc_ma50),
                "btc_above_ma120": bool(btc_last > btc_ma120),
                "vix_gt_30_halved": bool(vix_val > 30.0),  # type: ignore[operator]
                "btc_realized_vol20": round(btc_vol20, 4),
            },
            "reason": "BTC 站稳 MA50 & MA120" if btc_up else "BTC 低于 MA50/MA120，量化禁止左侧趋势做多",
        }

    # --- S2: Risk-Off Gold Rotation ---
    if not kline_fresh or not vix_ok or not gold_ok or btc_ma50 is None or gold_ma100 is None or gold_last is None:
        s2 = {
            "id": "S2",
            "label": "黄金避险",
            "status": "UNAVAILABLE",
            "baseline_weight": None,
            "max_weight": 0.40,
            "reason": "真实 FRED VIX 或 GOLD 水位不足/过期",
        }
    else:
        gold_up = gold_last > gold_ma100
        btc_weak = btc_last < btc_ma50
        vix_safe = vix_val < 30.0  # type: ignore[operator]
        active_s2 = bool(btc_weak and gold_up and vix_safe)
        w_s2 = 0.40 if active_s2 else 0.0
        if not vix_safe:
            why_s2 = f"VIX={vix_val:.2f} >= 30 流动性挤兑否决黄金避险"
        elif active_s2:
            why_s2 = "BTC 走弱且黄金 > MA100 且 VIX < 30，允许 40% 黄金避险"
        else:
            why_s2 = "黄金弱于 MA100 或 BTC 处于多头趋势，不启用黄金避险"
        s2 = {
            "id": "S2",
            "label": "黄金避险",
            "status": "ACTIVE" if w_s2 > 0 else "FLAT",
            "baseline_weight": w_s2,
            "max_weight": 0.40,
            "signals": {
                "btc_below_ma50": btc_weak,
                "gold_above_ma100": gold_up,
                "vix_below_30": vix_safe,
            },
            "reason": why_s2,
        }

    # --- S3: Bear Broad Liquid-Alt Hedge ---
    rel_liq = (1.0 + liq_alt_ew).cumprod() / (1.0 + btc_ret.reindex(liq_alt_ew.index).fillna(0.0)).cumprod()
    rel_ma50 = rel_liq.rolling(50).mean()
    if not kline_fresh or not (sp_ok or vix_ok) or btc_ma50 is None or len(rel_ma50.dropna()) == 0:
        s3 = {
            "id": "S3",
            "label": "熊市对冲篮子",
            "status": "UNAVAILABLE",
            "baseline_weight": None,
            "paired_legs": {"long_btc": None, "short_liquid_alts": None, "paired": True},
            "max_weight": 0.35,
            "reason": "山寨流动性篮子或宏观指标缺失/过期",
        }
    else:
        rel_weak = bool(float(rel_liq.iloc[-1]) < float(rel_ma50.iloc[-1]))
        macro_risk_off = bool((sp_ok and sp_last is not None and sp_ma50 is not None and sp_last < sp_ma50) or (vix_ok and vix_val is not None and vix_val > 20.0))
        active_s3 = bool(n_liq_alts_today >= 15 and btc_last < btc_ma50 and rel_weak and macro_risk_off)
        s3 = {
            "id": "S3",
            "label": "熊市对冲篮子",
            "status": "ACTIVE" if active_s3 else "FLAT",
            "baseline_weight": 0.35 if active_s3 else 0.0,
            "paired_legs": {
                "long_btc": 0.35 if active_s3 else 0.0,
                "short_liquid_alts": -0.30 if active_s3 else 0.0,
                "paired": True,
                "n_liquid_alts": n_liq_alts_today,
            },
            "max_weight": 0.35,
            "signals": {
                "n_liquid_alts_ge_15": n_liq_alts_today >= 15,
                "btc_below_ma50": btc_last < btc_ma50,
                "liq_alt_vs_btc_below_ma50": rel_weak,
                "macro_risk_off": macro_risk_off,
            },
            "reason": "满足山寨相对弱势与宏观风险门控，配对开启 +0.35 BTC / -0.30 液态山寨篮子" if active_s3 else "未同时满足熊市对冲条件",
        }

    # --- S4: Satellite E33+E32 Active 72h Hold Candidates ---
    if not kline_fresh:
        s4 = {
            "id": "S4",
            "label": "超跌反弹短打",
            "status": "UNAVAILABLE",
            "baseline_weight": None,
            "max_weight": 0.15,
            "active_candidates": [],
            "reason": "1h K线数据过期，无法确认最新 E33+E32 孤立短打候选",
        }
    else:
        recent_ev = _scan_s4_events(
            bn_dir,
            exclude=stock_commod,
            cutoff_ms=cutoff_ms,
            since_ms=cutoff_ms - 10 * 24 * HOUR_MS,
        )
        active_cands = [e for e in recent_ev if e["expire_ts_ms"] > cutoff_ms]
        n_active = min(len(active_cands), 3)
        w_s4 = round(n_active * 0.05, 4)
        s4 = {
            "id": "S4",
            "label": "超跌反弹短打",
            "status": "ACTIVE" if n_active > 0 else "FLAT",
            "baseline_weight": w_s4,
            "max_weight": 0.15,
            "per_trade_weight": 0.05,
            "active_candidates": active_cands[:3],
            "recent_7d_qualified_count": len(recent_ev),
            "reason": f"72h 持仓窗内命中 {len(active_cands)} 个孤立慢洗确认标的" if n_active > 0 else "近 72h 无符合 E33+E32 液态孤立慢洗的触发标的",
        }

    sensors = _load_sensors(as_of_utc=as_of_utc, e21_csv=e21_path, otc_csv=otc_path)
    overall_ok = all(s.get("status") != "UNAVAILABLE" for s in (s1, s2, s3, s4))

    return {
        "schema_version": "quant_snapshot.v1",
        "as_of_utc": as_of_utc.isoformat(),
        "status": "OK" if overall_ok else "DEGRADED",
        "data_health": {
            "kline_age_hours": kline_age_h,
            "kline_fresh": kline_fresh,
            "btc_last_bar_utc": (
                datetime.fromtimestamp(int(btc_meta["max_open_time_ms"]) / 1000.0, tz=timezone.utc).isoformat()
                if btc_meta["max_open_time_ms"]
                else None
            ),
            "active_coins_loaded": len(px_dict),
            "liquid_alts_ge_10m": n_liq_alts_today,
        },
        "market_metrics": {
            "btc_price": round(btc_last, 2),
            "btc_ma50": round(btc_ma50, 2) if btc_ma50 else None,
            "btc_ma120": round(btc_ma120, 2) if btc_ma120 else None,
            "btc_ma200": round(btc_ma200, 2) if btc_ma200 else None,
            "btc_realized_vol20": round(btc_vol20, 4) if btc_vol20 else None,
            "sp500": macro_meta["SP500"]["last_value"],
            "sp500_ma50": round(sp_ma50, 2) if sp_ma50 else None,
            "sp500_date": macro_meta["SP500"]["last_date"],
            "vix": vix_val,
            "vix_date": macro_meta["VIX"]["last_date"],
            "vix_synth": macro_meta["VIX_SYNTH"]["last_value"],
            "us10y": macro_meta["US10Y"]["last_value"],
            "gold": macro_meta["GOLD"]["last_value"],
            "gold_ma100": round(gold_ma100, 2) if gold_ma100 else None,
            "gold_date": macro_meta["GOLD"]["last_date"],
            "wti": macro_meta["WTI"]["last_value"],
            "dxy_udi": macro_meta["DXY"]["last_value"],
        },
        "macro_watermarks": macro_meta,
        "sensors": sensors,
        "sleeves": {"S1": s1, "S2": s2, "S3": s3, "S4": s4},
    }


def _perf_stats(r: pd.Series) -> dict[str, Any]:
    r = r.dropna()
    if r.empty:
        return {}
    eq = (1.0 + r).cumprod()
    cagr = float(eq.iloc[-1] ** (365.0 / len(r)) - 1.0)
    vol = float(r.std() * np.sqrt(365.0))
    sh = float(r.mean() / r.std() * np.sqrt(365.0)) if r.std() > 0 else 0.0
    x = r.to_numpy(dtype=float)
    T = len(x)
    mu = float(x.mean())
    dm = x - mu
    nw_v = float(np.dot(dm, dm) / T + sum(2.0 * (1.0 - L / 8.0) * (np.dot(dm[L:], dm[:-L]) / T) for L in range(1, 8)))
    nw_t = float(mu / np.sqrt(nw_v / T)) if nw_v > 0 else 0.0
    mdd = float((eq / eq.cummax() - 1.0).min())
    calmar = float(cagr / abs(mdd)) if mdd < 0 else None
    yrs = {str(int(y)): round(float((1.0 + s).prod() - 1.0) * 100.0, 2) for y, s in r.groupby(r.index.year)}
    oct6_slice = r.loc["2026-10-06":]
    oct6_ret = round(float(((1.0 + oct6_slice).prod() - 1.0) * 100.0), 2) if len(oct6_slice) else None
    return {
        "cagr_pct": round(cagr * 100.0, 2),
        "vol_pct": round(vol * 100.0, 2),
        "sharpe": round(sh, 3),
        "nw_t": round(nw_t, 3),
        "mdd_pct": round(mdd * 100.0, 2),
        "calmar": round(calmar, 3) if calmar is not None else None,
        "oct6_onward_pct": oct6_ret,
        "yearly_pct": yrs,
    }


def export_backtest_receipt(
    out_dir: Path | None = None,
    *,
    bn_kl_dir: Path | None = None,
    dl_kl_dir: Path | None = None,
    macro_dir: Path | None = None,
    processed_dir: Path | None = None,
) -> tuple[Path, Path]:
    """复算并导出 2020-07-01 至最新交易日的四袖全天候回测回执与逐日权重 CSV。"""
    rep_dir = out_dir or (PROJECT_ROOT / "reports" / "decision_support")
    rep_dir.mkdir(parents=True, exist_ok=True)
    bn_dir = bn_kl_dir or (Path(str(paths.binance_free.raw_1h)) / "klines")
    dl_dir = dl_kl_dir or (Path(str(paths.project.data)) / "delisted_raw")
    m_dir = macro_dir or Path(str(paths.coinglass.macro))
    proc_dir = processed_dir or (PROJECT_ROOT / "data" / "processed")
    stock_commod = _load_stock_commod()

    px_dl, qv_dl, _ = _load_1h_panel_to_daily(dl_dir, exclude=stock_commod, min_days=90)
    px_bn, qv_bn, _ = _load_1h_panel_to_daily(bn_dir, exclude=stock_commod, min_days=90)
    px_df = pd.DataFrame({**px_dl, **px_bn}).sort_index()
    qv_df = pd.DataFrame({**qv_dl, **qv_bn}).reindex(px_df.index).fillna(0.0)
    ret_df = px_df.pct_change().where(lambda x: (x > -0.95) & (x < 3.0))

    liq_mask = (qv_df.rolling(30, min_periods=15).median().shift(1) >= LIQUID_ALT_FLOOR_USD) & (
        px_df.notna().rolling(60).sum().shift(1) >= 60
    )
    for ms in ("BTCUSDT", "ETHUSDT"):
        if ms in liq_mask.columns:
            liq_mask[ms] = False
    liq_alt_ew = ret_df.where(liq_mask).mean(axis=1).fillna(0.0)
    n_liq_alts = liq_mask.sum(axis=1)

    btc = px_df["BTCUSDT"].dropna()
    btc_ret = btc.pct_change().fillna(0.0)
    sp500 = _read_macro_series("SP500", macro_dir=m_dir, processed_dir=proc_dir).reindex(px_df.index).ffill()
    vix = _read_macro_series("VIX", macro_dir=m_dir, processed_dir=proc_dir).reindex(px_df.index).ffill()
    gold = _read_macro_series("GOLD", macro_dir=m_dir, processed_dir=proc_dir).reindex(px_df.index).ffill()
    gold_ret = gold.pct_change().fillna(0.0)

    btc_vol20 = btc_ret.rolling(20).std() * np.sqrt(365.0)
    vt = (0.35 / btc_vol20.clip(lower=0.20)).clip(0.30, 1.10)

    btc_up = ((btc > btc.rolling(50).mean()) & (btc > btc.rolling(120).mean())).astype(float)
    vdamp = np.where(vix > 30.0, 0.5, 1.0)
    w_s1 = _buffer_weights((btc_up * vdamp * vt).shift(1), 0.20)
    r_s1 = w_s1 * btc_ret - w_s1.diff().abs().fillna(0.0) * COST_LEG - w_s1.abs() * (FUNDING_DRAG_ANNUAL / 365.0)

    gold_cond = ((btc < btc.rolling(50).mean()) & (gold > gold.rolling(100).mean()) & (vix < 30.0)).astype(float)
    w_s2 = _buffer_weights((0.40 * gold_cond).shift(1), 0.15)
    r_s2 = w_s2 * gold_ret - w_s2.diff().abs().fillna(0.0) * 0.0015

    rel_liq = (1.0 + liq_alt_ew).cumprod() / (1.0 + btc_ret).cumprod()
    disp_cond = (
        (n_liq_alts >= 15)
        & (btc < btc.rolling(50).mean())
        & (rel_liq < rel_liq.rolling(50).mean())
        & ((sp500 < sp500.rolling(50).mean()) | (vix > 20.0))
    )
    disp_wk = disp_cond.shift(1).fillna(False).resample("7D").first().reindex(px_df.index).ffill().fillna(False)
    wb_s3 = pd.Series(np.where(disp_wk, 0.35, 0.0), index=px_df.index)
    wa_s3 = pd.Series(np.where(disp_wk, -0.30, 0.0), index=px_df.index)
    r_s3 = (
        wb_s3 * btc_ret
        + wa_s3 * liq_alt_ew
        - (wb_s3.diff().abs().fillna(0.0) + wa_s3.diff().abs().fillna(0.0)) * COST_LEG
        - (wb_s3.abs() + wa_s3.abs()) * (FUNDING_DRAG_ANNUAL / 365.0)
    )

    # S4: 227 历史事件 (至 2026-08-12) + 前向扫描 OOS (2026-08-12+)
    s4_trades: list[tuple[pd.Timestamp, float]] = []
    ev227_path = PROJECT_ROOT / "reports" / "lab_geometry_crowd_227_events.csv"
    cut_227_ms = int(pd.Timestamp("2026-08-12 12:00:00", tz="UTC").timestamp() * 1000)
    if ev227_path.exists():
        df227 = pd.read_csv(ev227_path)
        df227["dt"] = pd.to_datetime(df227["ts"], unit="ms", utc=True)
        df227["r_exec"] = ((1.0 + df227["r72"]) / (1.0 + df227["r4"]) - 1.0 - COST_RT).clip(lower=-0.30, upper=0.80)
        e33_liq = df227[
            (df227["conf4"] == True)  # noqa: E712
            & (df227["path_eff"] <= E33_PATH_EFF_MAX)
            & (df227["isolated"] == True)  # noqa: E712
            & (df227["qv24"].fillna(0) >= LIQUID_ALT_FLOOR_USD)
            & (~df227["is_stockish"].fillna(False))
        ].dropna(subset=["r_exec"])
        s4_trades.extend((r["dt"].tz_localize(None).normalize(), float(r["r_exec"])) for _, r in e33_liq.iterrows())
        cut_227_ms = max(cut_227_ms, int(df227["ts"].max()))

    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    oos_events = _scan_s4_events(bn_dir, exclude=stock_commod, cutoff_ms=now_ms, since_ms=cut_227_ms + 1)
    for ev in oos_events:
        if ev["r72_net54"] is not None:
            d0 = pd.Timestamp(ev["signal_ts_ms"], unit="ms", tz="UTC").tz_localize(None).normalize()
            s4_trades.append((d0, float(ev["r72_net54"])))

    r_s4 = pd.Series(0.0, index=px_df.index)
    conc_s4 = pd.Series(0, index=px_df.index)
    for d0, r_ex in sorted(s4_trades, key=lambda x: x[0]):
        dh = px_df.index[(px_df.index > d0) & (px_df.index <= d0 + pd.Timedelta(days=3))]
        if len(dh) == 0 or (conc_s4.loc[dh] >= 3).any():
            continue
        conc_s4.loc[dh] += 1
        r_s4.loc[dh] += 0.05 * (r_ex / len(dh))

    start = "2020-07-01"
    idx_e = px_df.loc[start:].index
    r1 = r_s1.reindex(idx_e).fillna(0.0)
    r2 = r_s2.reindex(idx_e).fillna(0.0)
    r3 = r_s3.reindex(idx_e).fillna(0.0)
    r4 = r_s4.reindex(idx_e).fillna(0.0)
    r_comb = r1 + r2 + r3 + r4

    weights_df = pd.DataFrame(
        {
            "date": idx_e.strftime("%Y-%m-%d"),
            "w_s1_btc": w_s1.reindex(idx_e).fillna(0.0).round(4).to_numpy(),
            "w_s2_gold": w_s2.reindex(idx_e).fillna(0.0).round(4).to_numpy(),
            "w_s3_long_btc": wb_s3.reindex(idx_e).fillna(0.0).round(4).to_numpy(),
            "w_s3_short_alts": wa_s3.reindex(idx_e).fillna(0.0).round(4).to_numpy(),
            "w_s4_notional": (conc_s4.reindex(idx_e).fillna(0) * 0.05).round(4).to_numpy(),
            "ret_combined": r_comb.round(6).to_numpy(),
            "equity_combined": (1.0 + r_comb).cumprod().round(6).to_numpy(),
        }
    )
    csv_path = rep_dir / "four_sleeve_daily_weights.csv"
    weights_df.to_csv(csv_path, index=False, encoding="utf-8")

    receipt = {
        "schema_version": "four_sleeve_backtest_receipt.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "sample_span": {
            "start": str(idx_e[0].date()),
            "end": str(idx_e[-1].date()),
            "days": int(len(idx_e)),
            "active_coins": len(px_bn),
            "delisted_coins": len(px_dl),
        },
        "cost_model": {
            "per_leg_bps": 27,
            "roundtrip_bps": 54,
            "annual_funding_drag": FUNDING_DRAG_ANNUAL,
            "liquid_alt_floor_usd": LIQUID_ALT_FLOOR_USD,
            "s4_winsor_bounds": [-0.30, 0.80],
        },
        "benchmarks": {
            "btc_buy_hold": _perf_stats(btc_ret.reindex(idx_e).fillna(0.0)),
            "ew_liquid_alts": _perf_stats(liq_alt_ew.reindex(idx_e).fillna(0.0)),
        },
        "sleeves": {
            "S1": _perf_stats(r1),
            "S2": _perf_stats(r2),
            "S3": _perf_stats(r3),
            "S4": _perf_stats(r4),
            "COMBINED": _perf_stats(r_comb),
        },
        "daily_weights_csv": str(csv_path),
    }
    json_path = rep_dir / "four_sleeve_backtest_receipt.json"
    atomic_write_json(json_path, receipt)
    return json_path, csv_path


def main() -> int:
    ap = argparse.ArgumentParser(description="生成四袖全天候量化快照与回测回执（只读）")
    ap.add_argument("--as-of", default=None, help="ISO8601 时间戳（可选，默认当前 UTC 时间）")
    ap.add_argument("--export-backtest-receipt", action="store_true", help="同时重算并导出 6.4 年回测回执")
    args = ap.parse_args()

    as_of_dt = None
    if args.as_of:
        s = args.as_of.strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        as_of_dt = datetime.fromisoformat(s)
        if as_of_dt.tzinfo is None:
            as_of_dt = as_of_dt.replace(tzinfo=timezone.utc)

    rep_dir = Path(str(paths.project.reports)) / "decision_support"
    q_dir = rep_dir / "quant"
    if args.export_backtest_receipt:
        jpath, cpath = export_backtest_receipt(rep_dir)
        rec = json.loads(jpath.read_text(encoding="utf-8"))
        comb = rec["sleeves"]["COMBINED"]
        print(
            f"[quant] backtest receipt exported -> {jpath} | "
            f"CAGR={comb['cagr_pct']}% Vol={comb['vol_pct']}% Sharpe={comb['sharpe']} "
            f"NW_t={comb['nw_t']} MDD={comb['mdd_pct']}%"
        )

    snap = build_quant_snapshot(as_of=as_of_dt)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    latest_path = q_dir / "latest.json"
    arch_path = q_dir / f"{stamp}.json"
    atomic_write_json(latest_path, snap)
    atomic_write_json(arch_path, snap)

    print(f"[quant] snapshot status={snap['status']} -> {latest_path}")
    for k, sl in snap.get("sleeves", {}).items():
        print(f"  {k} ({sl.get('label')}): status={sl.get('status')} w={sl.get('baseline_weight')} | {sl.get('reason')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
