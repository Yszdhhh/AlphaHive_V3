r"""231 — 可执行 4h 窗 MFE（无 12h 前视）S0。

入场语义：wash 事件后 **4h 确认时点** 才可交易 → 特征只用 [ts, ts+4h] 已实现路径。
  - mfe_4h = max(close[t..t+4h])/close[t] - 1
  - 仅在 conf4==True（r4>0）子集上做三分位
  - 目标 r168（从事件 ts 起，与 225 一致；成本 27bps×2）
  - residual vs r4：OLS 残差 uplift

输出：reports/mfe4h_executable_s0_231.md
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from harness.lib.klines_store import load_klines  # noqa: E402

EV = ROOT / "reports" / "lab_multi_s0_225_events.csv"
OUT = ROOT / "reports" / "mfe4h_executable_s0_231.md"
HOUR = 3_600_000
SEED = 20260812
COST = 0.0027 * 2


def boot_ci(x, n=600):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) < 15:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(SEED)
    b = [float(np.mean(rng.choice(x, len(x), True))) for _ in range(n)]
    lo, hi = np.percentile(b, [2.5, 97.5])
    return float(np.mean(x)), float(lo), float(hi)


def mfe_4h(sym: str, ts: int, cache: dict) -> float:
    if sym not in cache:
        try:
            df = load_klines(sym, source="auto")
            cache[sym] = df.set_index("open_time").sort_index()
        except Exception:
            cache[sym] = None
    df = cache[sym]
    if df is None:
        return float("nan")
    idx = df.index.to_numpy(dtype=np.int64)
    i0 = int(np.searchsorted(idx, ts, side="right") - 1)
    if i0 < 0:
        return float("nan")
    t1 = ts + 4 * HOUR
    i1 = int(np.searchsorted(idx, t1, side="right") - 1)
    if i1 <= i0:
        return float("nan")
    c = pd.to_numeric(df["close"].iloc[i0 : i1 + 1], errors="coerce").to_numpy(float)
    if len(c) < 2 or not np.isfinite(c[0]) or c[0] <= 0:
        return float("nan")
    return float(np.nanmax(c) / c[0] - 1.0)


def main() -> int:
    if not EV.exists():
        print("missing 225 events")
        return 1
    ev = pd.read_csv(EV)
    ev = ev[ev["conf4"] == True].copy()  # noqa: E712
    cache = {}
    ev["mfe4h"] = [mfe_4h(r.symbol, int(r.ts), cache) for r in ev.itertuples()]
    ev = ev.dropna(subset=["mfe4h", "r168", "r4"])
    # terciles
    ev["bin"] = pd.qcut(ev["mfe4h"].rank(method="first"), 3, labels=["T1", "T2", "T3"])
    base = ev["r168"].to_numpy(float)
    t3 = ev.loc[ev["bin"] == "T3", "r168"].to_numpy(float)
    bm, blo, bhi = boot_ci(base)
    tm, tlo, thi = boot_ci(t3)
    # uplift
    rng = np.random.default_rng(SEED)
    diffs = [
        float(np.mean(rng.choice(t3, len(t3), True)) - np.mean(rng.choice(base, len(base), True)))
        for _ in range(500)
    ]
    up, ulo, uhi = float(np.mean(t3) - np.mean(base)), *np.percentile(diffs, [2.5, 97.5])
    # residualize r168 on r4
    r4 = ev["r168"].to_numpy(float)
    x = ev["r4"].to_numpy(float)
    # actually residual of r168 ~ r4
    y = ev["r168"].to_numpy(float)
    mask = np.isfinite(x) & np.isfinite(y)
    X = np.column_stack([np.ones(mask.sum()), x[mask]])
    coef, _, _, _ = np.linalg.lstsq(X, y[mask], rcond=None)
    resid = np.full(len(ev), np.nan)
    resid[mask] = y[mask] - X @ coef
    ev["resid"] = resid
    t3r = ev.loc[ev["bin"] == "T3", "resid"].to_numpy(float)
    br = ev["resid"].to_numpy(float)
    t3r, br = t3r[np.isfinite(t3r)], br[np.isfinite(br)]
    if len(t3r) > 20 and len(br) > 20:
        rdiffs = [
            float(np.mean(rng.choice(t3r, len(t3r), True)) - np.mean(rng.choice(br, len(br), True)))
            for _ in range(500)
        ]
        rup, rlo, rhi = float(np.mean(t3r) - np.mean(br)), *np.percentile(rdiffs, [2.5, 97.5])
    else:
        rup = rlo = rhi = float("nan")

    # time split
    cut = int(pd.Timestamp("2025-01-01", tz="UTC").timestamp() * 1000)
    pre = ev.loc[(ev["bin"] == "T3") & (ev["ts"] < cut), "r168"].to_numpy(float)
    post = ev.loc[(ev["bin"] == "T3") & (ev["ts"] >= cut), "r168"].to_numpy(float)
    pre_m, post_m = float(np.nanmean(pre)), float(np.nanmean(post))
    same = np.isfinite(pre_m) and np.isfinite(post_m) and pre_m > 0 and post_m > 0

    gates = {
        "t3_ci_lo_gt_0": np.isfinite(tlo) and tlo > 0,
        "t3_med_ge_0": float(np.nanmedian(t3)) >= 0,
        "uplift_ge_0p75pp": up >= 0.0075 and ulo > 0,
        "residual_uplift_ci_gt_0": np.isfinite(rlo) and rlo > 0,
        "time_split_same_pos": same,
        "n_t3_ge_80": len(t3) >= 80,
        "net27_gt_0": float(np.nanmean(t3) - COST) > 0,
    }
    # executable: no look-ahead by construction
    paper = all(gates.values())
    s0 = gates["t3_ci_lo_gt_0"] and gates["t3_med_ge_0"] and gates["n_t3_ge_80"]

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    md = f"""# 231 可执行 4h-MFE S0（无 12h 前视）

- date: {now}
- conf4 n={len(ev)} · T3 n={len(t3)}
- 特征：事件后 **仅 4h** 已实现 MFE（确认时点可得）

## 结果

| 组 | n | mean r168 | CI | med |
|---|---:|---:|---|---:|
| all conf4 | {len(base)} | {bm*100:.2f}% | [{blo*100:.2f},{bhi*100:.2f}] | {float(np.nanmedian(base))*100:.2f}% |
| mfe4h T3 | {len(t3)} | {tm*100:.2f}% | [{tlo*100:.2f},{thi*100:.2f}] | {float(np.nanmedian(t3))*100:.2f}% |

- uplift T3−all: **{up*100:.2f}pp** CI[{ulo*100:.2f},{uhi*100:.2f}]
- residual uplift (ctrl r4): **{rup*100:.2f}pp** CI[{rlo*100:.2f},{rhi*100:.2f}]
- pre2025 / post2025 T3 mean: {pre_m*100:.2f}% / {post_m*100:.2f}% same_pos={same}
- T3 mean net27: {(float(np.nanmean(t3))-COST)*100:.2f}%

## 门控

{chr(10).join(f"- {k}: {v}" for k,v in gates.items())}

| S0_INTERESTING | {s0} |
| **PAPER_CANDIDATE (全部门控)** | **{paper}** |

## 说明

- 相对 229 的 12h MFE：本规格 **可在 T+4h 确认时计算**，无额外前视
- 仍非 historical_pass；接线 143 需 Owner
"""
    OUT.write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
