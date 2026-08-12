r"""233 — path_eff 账户层补测（夏普 / 频次 / 退出网格）。

事件：lab_geometry_crowd_227_events.csv
  基线：conf4==True
  过滤：path_eff 落在 conf4 全样本的低三分位（与 230 S1 主形态一致）

入场（对齐 143 账户 C 精神，无前视）：
  事件 ts 所在 bar 为 pos → 确认 r4=close[pos+4]/close[pos]-1>0
  → 入场 open[pos+5]；path_eff 用事件前路径（T0 已知）

退出网格：
  TIME_24 / TIME_72 / TIME_168（从入场 bar 起固定持有）
  STOP_20_MAX168：止损 -20%，最长 168h
  STOP_20_TRAIL50：止损 -20% + trailing 峰值回落 50%，最长 168h
  C_CONFIRM_163：入场后持有 163h 至 close（≈pos+168 收盘，同 143 C）

成本：单边 27bps 入+出（round-trip 54bps 近似：entry*(1+0.0027)、exit*(1-0.0027)）
仓位：$1000/事件，忽略并发资金约束（另报最大重叠仓位数）

输出：reports/path_eff_account_layer_233.md + csv
用法：python scripts/233_path_eff_account_layer.py
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from harness.lib.klines_store import resolve_path  # noqa: E402

EV_PATH = ROOT / "reports" / "lab_geometry_crowd_227_events.csv"
OUT_MD = ROOT / "reports" / "path_eff_account_layer_233.md"
OUT_CSV = ROOT / "reports" / "path_eff_account_layer_233_trades.csv"
OUT_EQ = ROOT / "reports" / "path_eff_account_layer_233_equity.csv"

ENTRY_NOMINAL = 1000.0
COST_BPS = 27.0  # 单边
SEED = 20260812


def load_prices(sym: str, cache: dict) -> pd.DataFrame | None:
    if sym in cache:
        return cache[sym]
    try:
        p = resolve_path(sym, "auto")
        kl = pd.read_parquet(p)
        tcol = "open_time" if "open_time" in kl.columns else "t"
        kl = kl[[tcol, "open", "high", "low", "close"]].copy()
        kl = kl.rename(columns={tcol: "open_time"})
        for c in ("open", "high", "low", "close"):
            kl[c] = pd.to_numeric(kl[c], errors="coerce")
        kl["open_time"] = pd.to_numeric(kl["open_time"], errors="coerce").astype("int64")
        kl = kl.dropna().drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)
        cache[sym] = kl if len(kl) > 200 else None
    except Exception:
        cache[sym] = None
    return cache[sym]


def simulate_trade(
    prices: pd.DataFrame,
    event_ts: int,
    mode: str,
) -> dict:
    """Return pnl_usd, hold_h, reason, entry_ts, exit_ts; NO_ENTRY if no confirm."""
    idx = prices["open_time"].to_numpy(dtype=np.int64)
    opens = prices["open"].to_numpy(dtype=float)
    highs = prices["high"].to_numpy(dtype=float)
    lows = prices["low"].to_numpy(dtype=float)
    closes = prices["close"].to_numpy(dtype=float)
    pos = int(np.searchsorted(idx, event_ts, side="right") - 1)
    if pos < 0 or pos + 6 >= len(prices):
        return {"status": "NO_DATA", "pnl_usd": np.nan, "hold_h": np.nan, "reason": "NO_DATA"}

    # 4h confirm
    if pos + 4 >= len(prices):
        return {"status": "NO_DATA", "pnl_usd": np.nan, "hold_h": np.nan, "reason": "NO_DATA"}
    r4 = closes[pos + 4] / closes[pos] - 1.0
    if not np.isfinite(r4) or r4 <= 0:
        return {"status": "NO_ENTRY", "pnl_usd": 0.0, "hold_h": np.nan, "reason": "NO_ENTRY"}

    entry_i = pos + 5
    if entry_i >= len(prices):
        return {"status": "NO_DATA", "pnl_usd": np.nan, "hold_h": np.nan, "reason": "NO_DATA"}
    entry = float(opens[entry_i])
    if not np.isfinite(entry) or entry <= 0:
        return {"status": "NO_DATA", "pnl_usd": np.nan, "hold_h": np.nan, "reason": "NO_DATA"}
    cost_frac = COST_BPS / 10000.0
    entry_net = entry * (1.0 + cost_frac)

    def finish(exit_i: int, reason: str) -> dict:
        exit_i = min(max(exit_i, entry_i), len(prices) - 1)
        exit_px = float(closes[exit_i]) * (1.0 - cost_frac)
        ret = exit_px / entry_net - 1.0
        return {
            "status": "TRADED",
            "pnl_usd": ret * ENTRY_NOMINAL,
            "ret": ret,
            "hold_h": float(exit_i - entry_i),
            "reason": reason,
            "entry_ts": int(idx[entry_i]),
            "exit_ts": int(idx[exit_i]),
            "entry_px": entry,
            "exit_px": float(closes[exit_i]),
        }

    if mode == "TIME_24":
        return finish(entry_i + 24, "TIME_24")
    if mode == "TIME_72":
        return finish(entry_i + 72, "TIME_72")
    if mode == "TIME_168":
        return finish(entry_i + 168, "TIME_168")
    if mode == "C_CONFIRM_163":
        # 从事件 pos 起 168 根 close，约入场后 163h
        return finish(pos + 168, "C_CONFIRM_163")

    # stop / trail from entry bar forward
    stop = -0.20
    trail = -0.50 if mode == "STOP_20_TRAIL50" else None
    max_hold = 168
    peak = entry
    exit_i = None
    reason = "MAX_HOLD"
    for i in range(entry_i + 1, min(entry_i + max_hold + 1, len(prices))):
        lo = float(lows[i])
        hi = float(highs[i])
        c = float(closes[i])
        peak = max(peak, hi)
        if lo <= entry * (1.0 + stop):
            exit_i, reason = i, "STOP"
            break
        if trail is not None and lo <= peak * (1.0 + trail):
            exit_i, reason = i, "TRAIL"
            break
    if exit_i is None:
        exit_i = min(entry_i + max_hold, len(prices) - 1)
    return finish(exit_i, reason)


def equity_stats(trades: pd.DataFrame) -> dict:
    """Build daily equity from exit timestamps; Sharpe on daily returns."""
    t = trades[trades["status"] == "TRADED"].copy()
    if t.empty:
        return {"sharpe": np.nan, "mdd": np.nan, "total_pnl": 0.0, "n": 0, "years": np.nan, "ann_trades": np.nan}
    t["exit_dt"] = pd.to_datetime(t["exit_ts"], unit="ms", utc=True)
    t["entry_dt"] = pd.to_datetime(t["entry_ts"], unit="ms", utc=True)
    t = t.sort_values("exit_dt")
    # daily pnl sum
    daily = t.groupby(t["exit_dt"].dt.floor("D"))["pnl_usd"].sum().sort_index()
    # full calendar index
    idx = pd.date_range(daily.index.min(), daily.index.max(), freq="D", tz="UTC")
    daily = daily.reindex(idx, fill_value=0.0)
    eq = 10_000.0 + daily.cumsum()
    rets = eq.pct_change().replace([np.inf, -np.inf], np.nan).dropna()
    if len(rets) < 10 or rets.std() == 0:
        sharpe = float("nan")
    else:
        sharpe = float(rets.mean() / rets.std() * np.sqrt(365))
    mdd = float((eq / eq.cummax() - 1.0).min())
    span_days = max((idx.max() - idx.min()).days, 1)
    years = span_days / 365.25
    n = len(t)
    # max concurrent: count overlapping [entry, exit]
    max_ov = 0
    ents = t["entry_ts"].to_numpy()
    exs = t["exit_ts"].to_numpy()
    for i in range(len(t)):
        ov = int(np.sum((ents <= ents[i]) & (exs > ents[i])))
        max_ov = max(max_ov, ov)
    return {
        "sharpe": sharpe,
        "mdd": mdd,
        "total_pnl": float(t["pnl_usd"].sum()),
        "mean_pnl": float(t["pnl_usd"].mean()),
        "med_pnl": float(t["pnl_usd"].median()),
        "win": float((t["pnl_usd"] > 0).mean()),
        "n": n,
        "years": years,
        "ann_trades": n / years if years > 0 else float("nan"),
        "max_concurrent": max_ov,
        "mean_hold_h": float(t["hold_h"].mean()),
    }


def run_book(ev: pd.DataFrame, mode: str, cache: dict) -> tuple[pd.DataFrame, dict]:
    rows = []
    for r in ev.itertuples():
        px = load_prices(r.symbol, cache)
        if px is None:
            continue
        sim = simulate_trade(px, int(r.ts), mode)
        rows.append(
            {
                "symbol": r.symbol,
                "ts": int(r.ts),
                "path_eff": float(r.path_eff),
                "mode": mode,
                **sim,
            }
        )
    df = pd.DataFrame(rows)
    st = equity_stats(df) if len(df) else {}
    return df, st


def fmt_st(name: str, st: dict) -> str:
    if not st or st.get("n", 0) == 0:
        return f"{name}: empty"
    return (
        f"{name}: n={st['n']} ann_trades={st['ann_trades']:.1f}/yr "
        f"mean_pnl=${st['mean_pnl']:.1f} med=${st['med_pnl']:.1f} win={st['win']*100:.0f}% "
        f"total=${st['total_pnl']:.0f} Sharpe={st['sharpe']:.2f} MDD={st['mdd']*100:.1f}% "
        f"max_concurrent={st['max_concurrent']} mean_hold={st['mean_hold_h']:.0f}h years={st['years']:.2f}"
    )


def main() -> int:
    if not EV_PATH.exists():
        print("missing geometry events; run 227 first")
        return 1
    ev = pd.read_csv(EV_PATH)
    conf = ev[ev["conf4"] == True].copy()  # noqa: E712
    conf = conf.dropna(subset=["path_eff", "ts", "symbol"])
    # freeze low tercile thresholds on full conf4 (same spirit as S0; account layer report both)
    q1 = conf["path_eff"].quantile(1 / 3)
    low = conf[conf["path_eff"] <= q1].copy()
    print(f"conf4={len(conf)} path_eff_low={len(low)} q1={q1:.4f}")

    modes = ["C_CONFIRM_163", "TIME_24", "TIME_72", "TIME_168", "STOP_20_MAX168", "STOP_20_TRAIL50"]
    cache: dict = {}
    all_trades = []
    lines = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines.append(f"# 233 path_eff 账户层补测\n")
    lines.append(f"- date: {now}")
    lines.append(f"- conf4 n={len(conf)} · path_eff≤q33 n={len(low)} (q33={q1:.4f})")
    lines.append(f"- 入场：4h 确认后下一 open；成本单边 {COST_BPS}bps×2")
    lines.append(f"- 名义 $1000/事件；Sharpe=日收益年化（√365）\n")

    summary_rows = []
    for label, book in [("BASE_CONF4", conf), ("PATH_EFF_LOW", low)]:
        lines.append(f"## {label}\n")
        for mode in modes:
            df, st = run_book(book, mode, cache)
            df["book"] = label
            all_trades.append(df)
            lines.append(f"- {fmt_st(mode, st)}")
            summary_rows.append({"book": label, "mode": mode, **st})
        lines.append("")

    # reason breakdown for best practical modes
    trades = pd.concat(all_trades, ignore_index=True)
    trades.to_csv(OUT_CSV, index=False)
    # equity for PATH_EFF_LOW C_CONFIRM_163
    pe = trades[(trades["book"] == "PATH_EFF_LOW") & (trades["mode"] == "C_CONFIRM_163") & (trades["status"] == "TRADED")]
    if len(pe):
        pe = pe.copy()
        pe["exit_dt"] = pd.to_datetime(pe["exit_ts"], unit="ms", utc=True)
        daily = pe.groupby(pe["exit_dt"].dt.floor("D"))["pnl_usd"].sum().sort_index()
        idx = pd.date_range(daily.index.min(), daily.index.max(), freq="D", tz="UTC")
        daily = daily.reindex(idx, fill_value=0.0)
        eq = pd.DataFrame({"date": idx, "pnl": daily.to_numpy(), "equity": 10000.0 + daily.cumsum().to_numpy()})
        eq.to_csv(OUT_EQ, index=False)

    sumdf = pd.DataFrame(summary_rows)
    lines.append("## 对照表（PATH_EFF_LOW vs BASE）\n")
    lines.append("```")
    lines.append(sumdf.to_string(index=False))
    lines.append("```\n")

    # exit reason mix for stop modes
    lines.append("## 退出原因占比（PATH_EFF_LOW）\n")
    for mode in ["STOP_20_MAX168", "STOP_20_TRAIL50", "C_CONFIRM_163"]:
        sub = trades[(trades["book"] == "PATH_EFF_LOW") & (trades["mode"] == mode)]
        if sub.empty:
            continue
        vc = sub["reason"].value_counts(normalize=True)
        lines.append(f"### {mode}\n```\n{vc.to_string()}\n```\n")

    # Lead read
    pe_c = sumdf[(sumdf.book == "PATH_EFF_LOW") & (sumdf.mode == "C_CONFIRM_163")]
    base_c = sumdf[(sumdf.book == "BASE_CONF4") & (sumdf.mode == "C_CONFIRM_163")]
    lines.append("## Lead 结论\n")
    if len(pe_c) and len(base_c):
        p, b = pe_c.iloc[0], base_c.iloc[0]
        lines.append(
            f"- 账户 C 口径：path_eff_low Sharpe={p['sharpe']:.2f} vs base {b['sharpe']:.2f}；"
            f"ann_trades={p['ann_trades']:.1f} vs {b['ann_trades']:.1f}；"
            f"MDD={p['mdd']*100:.1f}% vs {b['mdd']*100:.1f}%"
        )
        lines.append(
            f"- 频次：path_eff 过滤后约 **{p['ann_trades']:.0f} 笔/年**（历史跨度 {p['years']:.1f}y），"
            f"最大并发约 **{p['max_concurrent']}**"
        )
    lines.append(
        "- 若 TIME_24/72 Sharpe 显著高于 168：说明默认 168h 过长，应改退出\n"
        "- 若 STOP 严重拖累 mean：止损与 wash 反弹结构冲突（180 曾见）\n"
        "- **仍非 live**；纸面接线需 Owner\n"
    )
    lines.append(f"明细：`{OUT_CSV}`  权益：`{OUT_EQ}`\n")

    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"wrote {OUT_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
