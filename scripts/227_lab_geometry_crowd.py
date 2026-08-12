r"""227 — T2 washout 几何 + T3 事件拥挤度 S0（exploratory）。

输入：reports/lab_multi_s0_225_events.csv（若无则先跑 225）
避雷：不测 closed FAM depth-only 换皮；几何=路径形态，须 residual 对 conf4/vol。

输出：reports/lab_geometry_crowd_227.md
用法：python scripts/227_lab_geometry_crowd.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from harness.lib.klines_store import load_klines, resolve_path  # noqa: E402

EV_PATH = ROOT / "reports" / "lab_multi_s0_225_events.csv"
OUT = ROOT / "reports" / "lab_geometry_crowd_227.md"
OUT_CSV = ROOT / "reports" / "lab_geometry_crowd_227_events.csv"
HOUR = 3_600_000
SEED = 20260812
COST = 0.0027 * 2


def boot_ci(x: np.ndarray, n: int = 500) -> tuple[float, float, float]:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) < 10:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(SEED)
    boots = [float(np.mean(rng.choice(x, len(x), True))) for _ in range(n)]
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return float(np.mean(x)), float(lo), float(hi)


def pack(name: str, r: np.ndarray) -> dict:
    m, lo, hi = boot_ci(r)
    r = r[np.isfinite(r)]
    return {
        "name": name,
        "n": len(r),
        "mean": m,
        "med": float(np.median(r)) if len(r) else float("nan"),
        "ci_lo": lo,
        "ci_hi": hi,
        "pos": float(np.mean(r > 0)) if len(r) else float("nan"),
        "net27": float(np.mean(r - COST)) if len(r) else float("nan"),
    }


def line(p: dict) -> str:
    if p["n"] == 0:
        return f"{p['name']}: empty"
    return (
        f"{p['name']}: n={p['n']} mean={p['mean']*100:.2f}% med={p['med']*100:.2f}% "
        f"CI[{p['ci_lo']*100:.2f},{p['ci_hi']*100:.2f}] pos={p['pos']*100:.0f}% net27={p['net27']*100:.2f}%"
    )


def tag(p: dict) -> str:
    if p["n"] < 80:
        return "UNDERPOWERED"
    if np.isfinite(p["ci_lo"]) and p["ci_lo"] > 0 and p["med"] >= 0:
        return "S0_INTERESTING"
    if np.isfinite(p["mean"]) and p["mean"] > 0:
        return "S0_WEAK_POS"
    return "S0_WEAK_OR_NEG"


def pre_geometry(sym: str, ts: int, cache: dict) -> dict:
    """6-24h path before event: duration of drawdown, path efficiency, vol-to-trough."""
    if sym not in cache:
        try:
            df = load_klines(sym, source="auto")
            cache[sym] = df.set_index("open_time").sort_index()
        except Exception:
            cache[sym] = None
    df = cache[sym]
    if df is None or len(df) < 50:
        return {"dd_hours": np.nan, "path_eff": np.nan, "slow_flag": False}
    idx = df.index.to_numpy(dtype=np.int64)
    i = int(np.searchsorted(idx, ts, side="right") - 1)
    if i < 24:
        return {"dd_hours": np.nan, "path_eff": np.nan, "slow_flag": False}
    # lookback 24h window ending at event
    win = df.iloc[max(0, i - 24) : i + 1]
    c = pd.to_numeric(win["close"], errors="coerce").to_numpy(float)
    if len(c) < 6 or not np.isfinite(c).all():
        return {"dd_hours": np.nan, "path_eff": np.nan, "slow_flag": False}
    # hours from local max to trough (event)
    jmax = int(np.nanargmax(c))
    jmin = int(np.nanargmin(c))
    dd_hours = max(jmin - jmax, 0)  # bars ~ hours
    # path efficiency: |net| / sum|dr|  (low = choppy slow; high = straight V)
    dr = np.diff(c)
    sum_abs = np.nansum(np.abs(dr))
    net = abs(c[-1] - c[0])
    path_eff = net / sum_abs if sum_abs > 1e-12 else np.nan
    # slow: drawdown took >= 6h from peak and path_eff low (choppy)
    slow = (dd_hours >= 6) and np.isfinite(path_eff) and (path_eff < 0.5)
    return {"dd_hours": float(dd_hours), "path_eff": float(path_eff) if np.isfinite(path_eff) else np.nan, "slow_flag": bool(slow)}


def main() -> int:
    if not EV_PATH.exists():
        print("run 225 first")
        return 1
    ev = pd.read_csv(EV_PATH)
    print(f"events {len(ev)}")

    # --- T3 crowding: count events within ±2h across universe ---
    ts_all = ev["ts"].to_numpy(dtype=np.int64)
    order = np.argsort(ts_all)
    ts_sorted = ts_all[order]
    crowd = np.zeros(len(ev), dtype=int)
    win = 2 * HOUR
    for i, t in enumerate(ts_all):
        lo = int(np.searchsorted(ts_sorted, t - win, side="left"))
        hi = int(np.searchsorted(ts_sorted, t + win, side="right"))
        crowd[i] = hi - lo  # includes self
    ev["crowd"] = crowd
    ev["isolated"] = crowd <= 2  # self + at most 1 other
    ev["crowded"] = crowd >= 5

    # --- T2 geometry ---
    cache: dict = {}
    geos = [pre_geometry(r.symbol, int(r.ts), cache) for r in ev.itertuples()]
    geo = pd.DataFrame(geos)
    ev = pd.concat([ev.reset_index(drop=True), geo], axis=1)

    packs = []
    # baseline
    packs.append(pack("base_all_r168", ev["r168"].to_numpy(float)))
    packs.append(pack("base_conf4_r168", ev.loc[ev["conf4"] == True, "r168"].to_numpy(float)))  # noqa: E712

    # geometry
    packs.append(pack("T2_slow_path_r168", ev.loc[ev["slow_flag"] == True, "r168"].to_numpy(float)))  # noqa: E712
    packs.append(pack("T2_fast_v_r168", ev.loc[(ev["dd_hours"].fillna(0) <= 2) & (ev["path_eff"].fillna(1) >= 0.7), "r168"].to_numpy(float)))
    # residualize-ish: slow within conf4
    packs.append(
        pack(
            "T2_slow_x_conf4_r168",
            ev.loc[(ev["slow_flag"] == True) & (ev["conf4"] == True), "r168"].to_numpy(float),  # noqa: E712
        )
    )
    packs.append(
        pack(
            "T2_fast_x_conf4_r168",
            ev.loc[
                (ev["dd_hours"].fillna(0) <= 2)
                & (ev["path_eff"].fillna(1) >= 0.7)
                & (ev["conf4"] == True),  # noqa: E712
                "r168",
            ].to_numpy(float),
        )
    )
    # path_eff terciles among conf4
    c4 = ev[ev["conf4"] == True].copy()  # noqa: E712
    if c4["path_eff"].notna().sum() > 90:
        try:
            c4["pe_bin"] = pd.qcut(c4["path_eff"].rank(method="first"), 3, labels=["low_eff_choppy", "mid", "high_eff_straight"])
            for lab in ["low_eff_choppy", "mid", "high_eff_straight"]:
                packs.append(pack(f"T2_conf4_pe_{lab}_r168", c4.loc[c4["pe_bin"] == lab, "r168"].to_numpy(float)))
        except Exception as e:
            print("pe bin", e)

    # crowding
    packs.append(pack("T3_isolated_r168", ev.loc[ev["isolated"] == True, "r168"].to_numpy(float)))  # noqa: E712
    packs.append(pack("T3_crowded_r168", ev.loc[ev["crowded"] == True, "r168"].to_numpy(float)))  # noqa: E712
    packs.append(
        pack(
            "T3_isolated_x_conf4_r168",
            ev.loc[(ev["isolated"] == True) & (ev["conf4"] == True), "r168"].to_numpy(float),  # noqa: E712
        )
    )
    packs.append(
        pack(
            "T3_crowded_x_conf4_r168",
            ev.loc[(ev["crowded"] == True) & (ev["conf4"] == True), "r168"].to_numpy(float),  # noqa: E712
        )
    )
    # uplift isolated - crowded
    iso = ev.loc[ev["isolated"] == True, "r168"].to_numpy(float)  # noqa: E712
    crd = ev.loc[ev["crowded"] == True, "r168"].to_numpy(float)  # noqa: E712
    iso, crd = iso[np.isfinite(iso)], crd[np.isfinite(crd)]
    if len(iso) > 30 and len(crd) > 30:
        rng = np.random.default_rng(SEED)
        diffs = [
            float(np.mean(rng.choice(iso, len(iso), True)) - np.mean(rng.choice(crd, len(crd), True)))
            for _ in range(500)
        ]
        dmean = float(np.mean(iso) - np.mean(crd))
        dlo, dhi = np.percentile(diffs, [2.5, 97.5])
    else:
        dmean = dlo = dhi = float("nan")

    # T5 hygiene: stock tokens
    with (ROOT / "config" / "universe.json").open(encoding="utf-8") as f:
        stockish = set(json.load(f).get("disabled_pull_symbols", []))
    # also common stock token names in events
    stockish |= {"NVDAUSDT", "TSLAUSDT", "AAPLUSDT", "AMZNUSDT", "METAUSDT", "MSFTUSDT", "COINUSDT", "MSTRUSDT"}
    ev["is_stockish"] = ev["symbol"].isin(stockish)
    packs.append(pack("T5_pure_alt_r168", ev.loc[~ev["is_stockish"], "r168"].to_numpy(float)))
    packs.append(pack("T5_stockish_r168", ev.loc[ev["is_stockish"], "r168"].to_numpy(float)))
    packs.append(
        pack(
            "T5_pure_alt_conf4_r168",
            ev.loc[(~ev["is_stockish"]) & (ev["conf4"] == True), "r168"].to_numpy(float),  # noqa: E712
        )
    )

    # time split for interesting slices
    cut = int(pd.Timestamp("2025-01-01", tz="UTC").timestamp() * 1000)
    for name, mask in [
        ("conf4_pre2025", (ev["conf4"] == True) & (ev["ts"] < cut)),  # noqa: E712
        ("conf4_post2025", (ev["conf4"] == True) & (ev["ts"] >= cut)),  # noqa: E712
        ("slow_conf4_pre", (ev["slow_flag"] == True) & (ev["conf4"] == True) & (ev["ts"] < cut)),  # noqa: E712
        ("slow_conf4_post", (ev["slow_flag"] == True) & (ev["conf4"] == True) & (ev["ts"] >= cut)),  # noqa: E712
    ]:
        packs.append(pack(name, ev.loc[mask, "r168"].to_numpy(float)))

    ev.to_csv(OUT_CSV, index=False)

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"# 227 几何 + 拥挤度 + 池子卫生 S0\n",
        f"- date: {now}",
        f"- events: {len(ev)} from `{EV_PATH.name}`",
        f"- isolated−crowded mean Δ r168 = {dmean*100:.2f}% CI[{dlo*100:.2f},{dhi*100:.2f}]",
        f"- **exploratory；不宣布 GO**\n",
        "## 结果\n",
    ]
    for p in packs:
        lines.append(f"- **{tag(p)}** · {line(p)}")

    lines.append("\n## Lead 粗读\n")
    for key in [
        "base_conf4_r168",
        "T2_slow_x_conf4_r168",
        "T2_fast_x_conf4_r168",
        "T3_isolated_x_conf4_r168",
        "T3_crowded_x_conf4_r168",
        "T5_pure_alt_conf4_r168",
        "conf4_pre2025",
        "conf4_post2025",
    ]:
        p = next((x for x in packs if x["name"] == key), None)
        if p:
            lines.append(f"- {tag(p)} · {line(p)}")

    # decision flags
    iso_p = next(x for x in packs if x["name"] == "T3_isolated_x_conf4_r168")
    crd_p = next(x for x in packs if x["name"] == "T3_crowded_x_conf4_r168")
    slow_p = next(x for x in packs if x["name"] == "T2_slow_x_conf4_r168")
    lines.append("\n## 重大/可跟进标记\n")
    if np.isfinite(dlo) and dlo > 0:
        lines.append("- **T3 拥挤度**：孤立 − 拥挤 CI 下界 >0 → 环境门控候选")
    else:
        lines.append("- T3 拥挤度：孤立 vs 拥挤 uplift 未稳定过线")
    if tag(slow_p) == "S0_INTERESTING":
        lines.append("- **T2 慢路径×conf4**：S0_INTERESTING → 可进形态 holdout 候选")
    else:
        lines.append(f"- T2 慢路径×conf4：{tag(slow_p)}")
    if tag(iso_p) == "S0_INTERESTING" and iso_p["mean"] > crd_p["mean"]:
        lines.append("- **T3 孤立×conf4** 强于拥挤 → 与 cascade 叙事一致")

    lines.append(f"\n明细：`{OUT_CSV}`\n")
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
