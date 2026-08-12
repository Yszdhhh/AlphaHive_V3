r"""230 — path_eff（曲折吸筹）S1 holdout（一次冻结，exploratory）。

预注册：
  池：conf4==True 的 wash 事件（225 事件表）
  形态：path_eff 三分位，主形态 = 最低分位（low_eff_choppy）
  Select：前 80% 时间只用于确认「low 档 mean 最大」；Eval：后 20% 只评 low 档一次
  通过门控（纸面候选，非 historical_pass）：
    eval n≥80, CI_lo>0, med≥0, mean_net27>0, select/eval 同向

输入：reports/lab_geometry_crowd_227_events.csv（无则用 225 事件现算 path_eff）
输出：reports/path_eff_s1_holdout_230.md
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

EV = ROOT / "reports" / "lab_geometry_crowd_227_events.csv"
EV_FALLBACK = ROOT / "reports" / "lab_multi_s0_225_events.csv"
OUT = ROOT / "reports" / "path_eff_s1_holdout_230.md"
SEED = 20260812
COST = 0.0027 * 2


def boot_ci(x, n=800):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) < 10:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(SEED)
    b = [float(np.mean(rng.choice(x, len(x), True))) for _ in range(n)]
    lo, hi = np.percentile(b, [2.5, 97.5])
    return float(np.mean(x)), float(lo), float(hi)


def main() -> int:
    path = EV if EV.exists() else EV_FALLBACK
    if not path.exists():
        print("missing events; run 225/227 first")
        return 1
    ev = pd.read_csv(path)
    if "conf4" in ev.columns:
        ev = ev[ev["conf4"] == True].copy()  # noqa: E712
    if "path_eff" not in ev.columns or ev["path_eff"].isna().all():
        print("path_eff missing; run 227 first")
        return 1
    ev = ev.dropna(subset=["path_eff", "r168", "ts"]).sort_values("ts")
    # terciles on full then apply cut - for S1: cut by time first then tercile on select only
    cut_i = int(len(ev) * 0.8)
    cut_ts = int(ev.iloc[cut_i]["ts"])
    sel = ev[ev["ts"] < cut_ts].copy()
    tev = ev[ev["ts"] >= cut_ts].copy()

    # select: form choice among low/mid/high path_eff
    sel["bin"] = pd.qcut(sel["path_eff"].rank(method="first"), 3, labels=["low", "mid", "high"])
    rows = []
    for lab in ["low", "mid", "high"]:
        r = sel.loc[sel["bin"] == lab, "r168"].to_numpy(float)
        m, lo, hi = boot_ci(r)
        rows.append({"bin": lab, "n": len(r), "mean": m, "med": float(np.median(r)), "ci_lo": lo, "ci_hi": hi})
    form_df = pd.DataFrame(rows).sort_values("ci_lo", ascending=False)
    chosen = str(form_df.iloc[0]["bin"])
    # freeze: expected low
    # eval: tercile thresholds from select only
    q1, q2 = sel["path_eff"].quantile([1 / 3, 2 / 3]).to_list()

    def assign(pe):
        if pe <= q1:
            return "low"
        if pe <= q2:
            return "mid"
        return "high"

    tev = tev.copy()
    tev["bin"] = tev["path_eff"].map(assign)
    eval_r = tev.loc[tev["bin"] == chosen, "r168"].to_numpy(float)
    em, elo, ehi = boot_ci(eval_r)
    emed = float(np.median(eval_r[np.isfinite(eval_r)])) if np.isfinite(eval_r).any() else float("nan")
    enet = float(np.mean(eval_r[np.isfinite(eval_r)] - COST)) if np.isfinite(eval_r).any() else float("nan")
    n = int(np.isfinite(eval_r).sum())

    gates = {
        "n_ge_80": n >= 80,
        "ci_lo_gt_0": np.isfinite(elo) and elo > 0,
        "med_ge_0": np.isfinite(emed) and emed >= 0,
        "net27_gt_0": np.isfinite(enet) and enet > 0,
        "chosen_is_low": chosen == "low",
    }
    # paper candidate if all gates and chosen is the a-priori preferred low form
    paper = all(gates.values())
    # S1 formal: allow any chosen but report
    s1_pass = gates["n_ge_80"] and gates["ci_lo_gt_0"] and gates["med_ge_0"] and gates["net27_gt_0"]

    # pre/post within eval
    mid = int(np.median(tev["ts"])) if len(tev) else 0
    e1 = tev.loc[(tev["bin"] == chosen) & (tev["ts"] < mid), "r168"].to_numpy(float)
    e2 = tev.loc[(tev["bin"] == chosen) & (tev["ts"] >= mid), "r168"].to_numpy(float)
    m1 = float(np.nanmean(e1)) if len(e1) else float("nan")
    m2 = float(np.nanmean(e2)) if len(e2) else float("nan")
    same = np.isfinite(m1) and np.isfinite(m2) and np.sign(m1) == np.sign(m2) and m1 > 0 and m2 > 0

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    md = f"""# 230 path_eff S1 Holdout

- date: {now}
- source: `{path.name}`
- conf4 events: {len(ev)} · cut_ts={pd.Timestamp(cut_ts, unit='ms', tz='UTC')}
- **形态选择仅 select；eval 一次**

## Select 三分位

```
{form_df.to_string(index=False)}
```

### 选中形态 = **{chosen}**（规则：select CI 下界最大）

## Eval（选中形态一次评）

| 项 | 值 |
|---|---|
| n | {n} |
| mean r168 | {em*100:.2f}% |
| median | {emed*100:.2f}% |
| CI | [{elo*100:.2f}%, {ehi*100:.2f}%] |
| mean net27 | {enet*100:.2f}% |
| eval 半段 mean | {m1*100:.2f}% / {m2*100:.2f}% 同向正={same} |

## 门控

{chr(10).join(f"- {k}: {v}" for k,v in gates.items())}
- eval 半段同向: {same}

| **S1_PASS (stats)** | **{s1_pass}** |
| **PAPER_CANDIDATE (S1 + chosen=low 预声明偏好)** | **{paper and same}** |

## 纪律

- 不宣布 historical_pass / live
- 纸面候选仍需 Owner 签批进 143 账户规则
- 若 chosen≠low：记录为数据驱动形态，**不得**无预注册就当主规格
"""
    OUT.write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
