r"""234 — path_eff 因子有纪律优化（S0 探索，禁止无界搜索）。

预声明网格（仅这些，禁止再扩）：
  q_thresh ∈ {0.25, 0.33, 0.40}   # path_eff 上限分位
  hold_h   ∈ {48, 72, 96}
  add_isolated ∈ {False, True}    # 叠加 crowd 孤立
  add_vol15 ∈ {False, True}       # 叠加 vol_ratio≥1.5

方法：账户层（4h 确认入场 + 时间出 + 27bps 单边入场成本），同 233。
判据：Sharpe、med_pnl、MDD、ann_trades；报告最优，不自动改阈值。

输入：lab_geometry_crowd_227_events.csv
输出：reports/path_eff_optimize_s0_234.md
"""
from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

EV = ROOT / "reports" / "lab_geometry_crowd_227_events.csv"
OUT = ROOT / "reports" / "path_eff_optimize_s0_234.md"

# load 233 helpers
_spec = importlib.util.spec_from_file_location("acc", ROOT / "scripts" / "233_path_eff_account_layer.py")
acc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(acc)


def main() -> int:
    if not EV.exists():
        print("run 227 first")
        return 1
    ev = pd.read_csv(EV)
    conf = ev[ev["conf4"] == True].dropna(subset=["path_eff"]).copy()  # noqa: E712
    cache: dict = {}
    rows = []
    for q in (0.25, 0.33, 0.40):
        thr = float(conf["path_eff"].quantile(q))
        for hold in (48, 72, 96):
            for iso in (False, True):
                for vol in (False, True):
                    book = conf[conf["path_eff"] <= thr].copy()
                    if iso and "isolated" in book.columns:
                        book = book[book["isolated"] == True]  # noqa: E712
                    if vol and "vol_ratio" in book.columns:
                        book = book[book["vol_ratio"].fillna(0) >= 1.5]
                    if len(book) < 50:
                        continue
                    # patch mode dynamically: reuse simulate with TIME via mode string
                    # use TIME_72 style by temporarily mapping
                    mode = {48: "TIME_24", 72: "TIME_72", 96: "TIME_168"}  # remap below
                    # custom hold: call simulate_trade with TIME_72 only for 72; for 48/96 implement quick
                    trades = []
                    for r in book.itertuples():
                        px = acc.load_prices(r.symbol, cache)
                        if px is None:
                            continue
                        # confirm entry + hold
                        sim = _sim_hold(px, int(r.ts), hold)
                        if sim is None:
                            continue
                        trades.append(sim)
                    if not trades:
                        continue
                    tdf = pd.DataFrame(trades)
                    tdf["status"] = "TRADED"
                    st = acc.equity_stats(tdf)
                    rows.append({
                        "q": q, "thr": thr, "hold_h": hold,
                        "isolated": iso, "vol15": vol,
                        "n": st.get("n", 0),
                        "ann_trades": st.get("ann_trades", np.nan),
                        "sharpe": st.get("sharpe", np.nan),
                        "med_pnl": st.get("med_pnl", np.nan),
                        "mean_pnl": st.get("mean_pnl", np.nan),
                        "mdd": st.get("mdd", np.nan),
                        "win": st.get("win", np.nan),
                        "total_pnl": st.get("total_pnl", np.nan),
                        "max_concurrent": st.get("max_concurrent", np.nan),
                    })
                    print(f"q={q} hold={hold} iso={iso} vol={vol} n={st.get('n')} sharpe={st.get('sharpe')}")

    df = pd.DataFrame(rows)
    if df.empty:
        print("no rows")
        return 2
    # score: prefer sharpe, then med>0, then milder mdd
    df["score"] = (
        df["sharpe"].fillna(-9)
        + 0.3 * (df["med_pnl"].fillna(-999) > 0).astype(float)
        + 0.2 * (-df["mdd"].fillna(1))
    )
    df = df.sort_values("score", ascending=False)
    top = df.head(12)
    base = df[(df.q == 0.33) & (df.hold_h == 72) & (~df.isolated) & (~df.vol15)]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    md = [
        f"# 234 path_eff 有纪律优化 S0\n",
        f"- date: {now}",
        f"- 预声明网格：q∈{{0.25,0.33,0.40}} × hold∈{{48,72,96}} × isolated × vol15",
        f"- **禁止** 超出网格再搜；不自动改 PATH_EFF_Q33 / 72h\n",
        "## 当前纸面冻结（对照）\n",
        f"```\n{base.to_string(index=False) if len(base) else 'n/a'}\n```\n",
        "## Top 12 by score\n",
        f"```\n{top.to_string(index=False)}\n```\n",
        "## Lead 解读\n",
        "- 若 top 与冻结 (q=0.33,hold=72) 接近：优化空间有限，保持冻结\n",
        "- 若 isolated/vol15 稳定抬升 Sharpe 且 med>0、两时段未在此脚本切：可预注册下一形态再 holdout\n",
        "- **不得**因 top1 直接改 143 阈值（防过拟合）\n",
    ]
    OUT.write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))
    return 0


def _sim_hold(prices: pd.DataFrame, event_ts: int, hold_h: int) -> dict | None:
    idx = prices["open_time"].to_numpy(dtype=np.int64)
    opens = prices["open"].to_numpy(dtype=float)
    closes = prices["close"].to_numpy(dtype=float)
    pos = int(np.searchsorted(idx, event_ts, side="right") - 1)
    if pos < 0 or pos + 5 + hold_h >= len(prices):
        return None
    r4 = closes[pos + 4] / closes[pos] - 1.0
    if not np.isfinite(r4) or r4 <= 0:
        return None
    entry_i = pos + 5
    entry = float(opens[entry_i])
    cost = acc.COST_BPS / 10000.0
    entry_net = entry * (1 + cost)
    exit_px = float(closes[entry_i + hold_h]) * (1 - cost)
    ret = exit_px / entry_net - 1.0
    return {
        "pnl_usd": ret * acc.ENTRY_NOMINAL,
        "hold_h": float(hold_h),
        "entry_ts": int(idx[entry_i]),
        "exit_ts": int(idx[entry_i + hold_h]),
        "reason": f"TIME_{hold_h}",
    }


if __name__ == "__main__":
    raise SystemExit(main())
