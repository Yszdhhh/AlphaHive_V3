r"""229 — Post-confirm recovery-speed score S0 (exploratory, E18 / conf4 subset).

T7 pre-register (lab_research_menu_20260812):
  Universe: wash_cvd events with conf4==True (4h rebound confirm)
  Features (max 2 forms, rank terciles only; price path, NOT cvd_slope):
    (a) hours_to_plus2pct after event ts
    (b) 12h MFE after event ts
  Target: r168 (from lab_multi_s0_225_events.csv)
  Pass: top tercile mean r168 CI_lo>0 AND uplift vs all conf4 >=0.75pp with CI
  Fail: effect vanishes after controlling r4 (OLS residual)
  Costs note: 27bps RT
  Verdict only — no GO / historical_pass claim.

Input: reports/lab_multi_s0_225_events.csv + harness.lib.klines_store.load_klines
Output: reports/recovery_speed_s0_229.md
Usage: python scripts/229_recovery_speed_s0.py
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

EV_PATH = ROOT / "reports" / "lab_multi_s0_225_events.csv"
OUT = ROOT / "reports" / "recovery_speed_s0_229.md"
OUT_CSV = ROOT / "reports" / "recovery_speed_s0_229_events.csv"

HOUR = 3_600_000
SEED = 20260812
COST_RT = 0.0027  # 27 bps round-trip
PLUS2 = 0.02
MFE_H = 12
MAX_H_PLUS2 = 168
N_BOOT = 600
UPLIFT_MIN = 0.0075  # 0.75pp


def boot_ci(x: np.ndarray, n: int = N_BOOT) -> tuple[float, float, float]:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) < 10:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(SEED)
    boots = [float(np.mean(rng.choice(x, len(x), True))) for _ in range(n)]
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return float(np.mean(x)), float(lo), float(hi)


def boot_uplift(top: np.ndarray, base: np.ndarray, n: int = N_BOOT) -> tuple[float, float, float]:
    top = np.asarray(top, float)
    base = np.asarray(base, float)
    top = top[np.isfinite(top)]
    base = base[np.isfinite(base)]
    if len(top) < 10 or len(base) < 10:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(SEED)
    diffs = [
        float(np.mean(rng.choice(top, len(top), True)) - np.mean(rng.choice(base, len(base), True)))
        for _ in range(n)
    ]
    d = float(np.mean(top) - np.mean(base))
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return d, float(lo), float(hi)


def pack(name: str, r: np.ndarray) -> dict:
    m, lo, hi = boot_ci(r)
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    return {
        "name": name,
        "n": len(r),
        "mean": m,
        "med": float(np.median(r)) if len(r) else float("nan"),
        "ci_lo": lo,
        "ci_hi": hi,
        "pos": float(np.mean(r > 0)) if len(r) else float("nan"),
        "net27": float(np.mean(r - COST_RT)) if len(r) else float("nan"),
    }


def line(p: dict) -> str:
    if p["n"] == 0:
        return f"{p['name']}: empty"
    return (
        f"{p['name']}: n={p['n']} mean={p['mean']*100:.2f}% med={p['med']*100:.2f}% "
        f"CI[{p['ci_lo']*100:.2f},{p['ci_hi']*100:.2f}] pos={p['pos']*100:.0f}% "
        f"net27={p['net27']*100:.2f}%"
    )


def recovery_features(sym: str, ts: int, cache: dict) -> dict:
    """Price-path only: hours to +2% and 12h MFE after event close."""
    if sym not in cache:
        try:
            df = load_klines(sym, source="auto")
            cache[sym] = df
        except Exception:
            cache[sym] = None
    df = cache[sym]
    out = {"hours_to_plus2": np.nan, "mfe_12h": np.nan, "hit_plus2": False}
    if df is None or len(df) < 20:
        return out
    idx = df["open_time"].to_numpy(dtype=np.int64)
    close = pd.to_numeric(df["close"], errors="coerce").to_numpy(float)
    high = pd.to_numeric(df["high"], errors="coerce").to_numpy(float)
    i0 = int(np.searchsorted(idx, ts, side="right") - 1)
    if i0 < 0 or i0 >= len(close):
        return out
    base = close[i0]
    if not np.isfinite(base) or base <= 0:
        return out

    # 12h MFE on close path (event bar included as base, forward bars after)
    t_end_12 = ts + MFE_H * HOUR
    i1 = int(np.searchsorted(idx, t_end_12, side="right"))
    if i1 > i0 + 1:
        seg = close[i0 + 1 : i1]
        if len(seg) and np.isfinite(seg).any():
            out["mfe_12h"] = float(np.nanmax(seg) / base - 1.0)

    # hours to first +2% (use high when available, else close); cap MAX_H_PLUS2
    t_end = ts + MAX_H_PLUS2 * HOUR
    i2 = int(np.searchsorted(idx, t_end, side="right"))
    thr = base * (1.0 + PLUS2)
    hit_h = float(MAX_H_PLUS2)
    hit = False
    for j in range(i0 + 1, min(i2, len(close))):
        px = high[j] if np.isfinite(high[j]) else close[j]
        if not np.isfinite(px):
            continue
        if px >= thr:
            hit_h = float((idx[j] - ts) / HOUR)
            hit = True
            break
    out["hours_to_plus2"] = hit_h
    out["hit_plus2"] = hit
    return out


def residualize(y: np.ndarray, x: np.ndarray) -> np.ndarray:
    """OLS residual y ~ 1 + x; NaN where either missing."""
    y = np.asarray(y, float)
    x = np.asarray(x, float)
    resid = np.full(len(y), np.nan)
    m = np.isfinite(y) & np.isfinite(x)
    if m.sum() < 20:
        return resid
    X = np.column_stack([np.ones(m.sum()), x[m]])
    beta, _, _, _ = np.linalg.lstsq(X, y[m], rcond=None)
    resid[m] = y[m] - X @ beta
    return resid


def tercile_rank(s: pd.Series, ascending: bool) -> pd.Series:
    """Rank form → 3 equal bins. labels T1(worst)..T3(best) for the score direction."""
    v = s.copy()
    # rank: for ascending=True, higher raw = better; for False, lower raw = better
    if ascending:
        r = v.rank(method="first", ascending=True)
    else:
        r = v.rank(method="first", ascending=False)  # low hours → high rank
    # after transform, high rank = better
    try:
        bins = pd.qcut(r, 3, labels=["T1", "T2", "T3"])
    except ValueError:
        bins = pd.Series(pd.NA, index=s.index)
    return bins


def form_verdict(
    name: str,
    top: np.ndarray,
    base: np.ndarray,
    top_resid: np.ndarray,
    base_resid: np.ndarray,
) -> dict:
    p_top = pack(f"{name}_T3", top)
    p_base = pack(f"{name}_all_conf4", base)
    up, up_lo, up_hi = boot_uplift(top, base)
    # residual: top residual mean & uplift vs residual base (~0)
    m_res, res_lo, res_hi = boot_ci(top_resid)
    up_res, up_res_lo, up_res_hi = boot_uplift(top_resid, base_resid)

    ci_ok = np.isfinite(p_top["ci_lo"]) and p_top["ci_lo"] > 0
    uplift_ok = np.isfinite(up) and up >= UPLIFT_MIN and np.isfinite(up_lo) and up_lo > 0
    # residual survives if residual top mean CI_lo>0 OR residual uplift CI_lo>0 with uplift>=0.75pp
    resid_survives = (
        (np.isfinite(res_lo) and res_lo > 0)
        or (np.isfinite(up_res) and up_res >= UPLIFT_MIN and np.isfinite(up_res_lo) and up_res_lo > 0)
    )
    # weak residual: point residual uplift still positive but CI crosses 0
    resid_point_pos = np.isfinite(up_res) and up_res > 0

    if p_top["n"] < 80:
        verdict = "UNDERPOWERED"
    elif ci_ok and uplift_ok and resid_survives:
        verdict = "S0_PASS"
    elif ci_ok and uplift_ok and not resid_survives:
        verdict = "S0_FAIL_R4_CONTROL"
    elif ci_ok and np.isfinite(up) and up >= UPLIFT_MIN and not (np.isfinite(up_lo) and up_lo > 0):
        verdict = "S0_WEAK"  # uplift point ok but uplift CI soft
    elif ci_ok and not uplift_ok:
        verdict = "S0_WEAK"
    else:
        verdict = "S0_FAIL"

    return {
        "form": name,
        "verdict": verdict,
        "p_top": p_top,
        "p_base": p_base,
        "uplift": up,
        "uplift_lo": up_lo,
        "uplift_hi": up_hi,
        "resid_mean_T3": m_res,
        "resid_ci_lo": res_lo,
        "resid_ci_hi": res_hi,
        "resid_uplift": up_res,
        "resid_uplift_lo": up_res_lo,
        "resid_uplift_hi": up_res_hi,
        "resid_survives": resid_survives,
        "resid_point_pos": resid_point_pos,
        "ci_ok": ci_ok,
        "uplift_ok": uplift_ok,
    }


def main() -> int:
    if not EV_PATH.exists():
        print(f"missing {EV_PATH}; run 225 first")
        return 1

    ev_all = pd.read_csv(EV_PATH)
    # conf4 only (E18 subset)
    if ev_all["conf4"].dtype == object:
        conf_mask = ev_all["conf4"].astype(str).str.lower().isin(["true", "1", "yes"])
    else:
        conf_mask = ev_all["conf4"] == True  # noqa: E712
    ev = ev_all.loc[conf_mask].copy().reset_index(drop=True)
    print(f"all={len(ev_all)} conf4={len(ev)}")

    cache: dict = {}
    feats = [recovery_features(str(r.symbol), int(r.ts), cache) for r in ev.itertuples()]
    feat_df = pd.DataFrame(feats)
    ev = pd.concat([ev, feat_df], axis=1)

    # coverage
    cov_h = float(ev["hours_to_plus2"].notna().mean())
    cov_m = float(ev["mfe_12h"].notna().mean())
    hit_rate = float(ev["hit_plus2"].mean()) if "hit_plus2" in ev else float("nan")

    # residual target controlling r4
    r168 = ev["r168"].to_numpy(float)
    r4 = ev["r4"].to_numpy(float)
    ev["r168_resid_r4"] = residualize(r168, r4)

    # Form A: hours_to_plus2 — lower is faster → invert rank for T3=fast
    ok_a = ev["hours_to_plus2"].notna() & np.isfinite(ev["r168"])
    ev.loc[ok_a, "bin_hours"] = tercile_rank(ev.loc[ok_a, "hours_to_plus2"], ascending=False)

    # Form B: 12h MFE — higher is better
    ok_b = ev["mfe_12h"].notna() & np.isfinite(ev["r168"])
    ev.loc[ok_b, "bin_mfe12"] = tercile_rank(ev.loc[ok_b, "mfe_12h"], ascending=True)

    packs: list[dict] = []
    base_r = ev["r168"].to_numpy(float)
    packs.append(pack("all_conf4_r168", base_r))
    packs.append(pack("all_conf4_r168_resid_r4", ev["r168_resid_r4"].to_numpy(float)))

    results = []

    # hours form
    if "bin_hours" in ev.columns and (ev["bin_hours"] == "T3").sum() >= 10:
        for lab in ["T1", "T2", "T3"]:
            packs.append(pack(f"hours_to_plus2_{lab}_r168", ev.loc[ev["bin_hours"] == lab, "r168"].to_numpy(float)))
            packs.append(
                pack(
                    f"hours_to_plus2_{lab}_resid",
                    ev.loc[ev["bin_hours"] == lab, "r168_resid_r4"].to_numpy(float),
                )
            )
        top = ev.loc[ev["bin_hours"] == "T3", "r168"].to_numpy(float)
        top_res = ev.loc[ev["bin_hours"] == "T3", "r168_resid_r4"].to_numpy(float)
        base_res = ev["r168_resid_r4"].to_numpy(float)
        results.append(form_verdict("hours_to_plus2", top, base_r, top_res, base_res))
        # descriptive: mean hours in each bin
        for lab in ["T1", "T2", "T3"]:
            mh = float(ev.loc[ev["bin_hours"] == lab, "hours_to_plus2"].mean())
            print(f"  hours bin {lab}: mean_hours={mh:.1f} n={(ev['bin_hours']==lab).sum()}")
    else:
        results.append(
            {
                "form": "hours_to_plus2",
                "verdict": "UNDERPOWERED",
                "p_top": pack("hours_to_plus2_T3", np.array([])),
                "p_base": pack("all_conf4", base_r),
                "uplift": float("nan"),
                "uplift_lo": float("nan"),
                "uplift_hi": float("nan"),
                "resid_mean_T3": float("nan"),
                "resid_ci_lo": float("nan"),
                "resid_ci_hi": float("nan"),
                "resid_uplift": float("nan"),
                "resid_uplift_lo": float("nan"),
                "resid_uplift_hi": float("nan"),
                "resid_survives": False,
                "resid_point_pos": False,
                "ci_ok": False,
                "uplift_ok": False,
            }
        )

    # mfe form
    if "bin_mfe12" in ev.columns and (ev["bin_mfe12"] == "T3").sum() >= 10:
        for lab in ["T1", "T2", "T3"]:
            packs.append(pack(f"mfe_12h_{lab}_r168", ev.loc[ev["bin_mfe12"] == lab, "r168"].to_numpy(float)))
            packs.append(
                pack(
                    f"mfe_12h_{lab}_resid",
                    ev.loc[ev["bin_mfe12"] == lab, "r168_resid_r4"].to_numpy(float),
                )
            )
        top = ev.loc[ev["bin_mfe12"] == "T3", "r168"].to_numpy(float)
        top_res = ev.loc[ev["bin_mfe12"] == "T3", "r168_resid_r4"].to_numpy(float)
        base_res = ev["r168_resid_r4"].to_numpy(float)
        results.append(form_verdict("mfe_12h", top, base_r, top_res, base_res))
        for lab in ["T1", "T2", "T3"]:
            mm = float(ev.loc[ev["bin_mfe12"] == lab, "mfe_12h"].mean())
            print(f"  mfe12 bin {lab}: mean_mfe={mm*100:.2f}% n={(ev['bin_mfe12']==lab).sum()}")
    else:
        results.append(
            {
                "form": "mfe_12h",
                "verdict": "UNDERPOWERED",
                "p_top": pack("mfe_12h_T3", np.array([])),
                "p_base": pack("all_conf4", base_r),
                "uplift": float("nan"),
                "uplift_lo": float("nan"),
                "uplift_hi": float("nan"),
                "resid_mean_T3": float("nan"),
                "resid_ci_lo": float("nan"),
                "resid_ci_hi": float("nan"),
                "resid_uplift": float("nan"),
                "resid_uplift_lo": float("nan"),
                "resid_uplift_hi": float("nan"),
                "resid_survives": False,
                "resid_point_pos": False,
                "ci_ok": False,
                "uplift_ok": False,
            }
        )

    # Spearman IC raw (descriptive)
    def spearman(a: np.ndarray, b: np.ndarray) -> float:
        m = np.isfinite(a) & np.isfinite(b)
        if m.sum() < 30:
            return float("nan")
        return float(pd.Series(a[m]).corr(pd.Series(b[m]), method="spearman"))

    # speed scores: invert hours so higher=faster
    speed_h = -ev["hours_to_plus2"].to_numpy(float)
    speed_m = ev["mfe_12h"].to_numpy(float)
    ic_h = spearman(speed_h, r168)
    ic_m = spearman(speed_m, r168)
    ic_h_res = spearman(speed_h, ev["r168_resid_r4"].to_numpy(float))
    ic_m_res = spearman(speed_m, ev["r168_resid_r4"].to_numpy(float))
    ic_h_r4 = spearman(speed_h, r4)
    ic_m_r4 = spearman(speed_m, r4)

    ev.to_csv(OUT_CSV, index=False)

    # overall verdict: best form; no GO claim
    verdicts = [r["verdict"] for r in results]
    if "S0_PASS" in verdicts:
        overall = "S0_PASS"
    elif all(v == "UNDERPOWERED" for v in verdicts):
        overall = "UNDERPOWERED"
    elif any(v == "S0_FAIL_R4_CONTROL" for v in verdicts) and not any(v == "S0_PASS" for v in verdicts):
        # if any form only fails on r4 control and none pass
        if any(v in ("S0_WEAK", "S0_FAIL_R4_CONTROL") for v in verdicts) and all(
            v in ("S0_FAIL_R4_CONTROL", "S0_WEAK", "S0_FAIL", "UNDERPOWERED") for v in verdicts
        ):
            # prefer FAIL_R4 if both had raw strength
            if any(v == "S0_FAIL_R4_CONTROL" for v in verdicts):
                overall = "S0_FAIL_R4_CONTROL"
            else:
                overall = "S0_WEAK"
        else:
            overall = "S0_FAIL_R4_CONTROL"
    elif any(v == "S0_WEAK" for v in verdicts):
        overall = "S0_WEAK"
    else:
        overall = "S0_FAIL"

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# 229 Recovery-speed score S0 (E18 conf4 subset)\n",
        f"- date: {now}",
        f"- source: `{EV_PATH.name}` · conf4 n={len(ev)} / all={len(ev_all)}",
        f"- features: (a) hours_to_+2% after event · (b) 12h MFE · form=rank terciles",
        f"- target: r168 · cost note: 27bps RT · price path only (not cvd_slope)",
        f"- coverage: hours_to_plus2={cov_h*100:.0f}% hit_plus2={hit_rate*100:.0f}% mfe_12h={cov_m*100:.0f}%",
        f"- **exploratory / verdict only；不宣布 GO / historical_pass**\n",
        f"## VERDICT: **{overall}**\n",
        "## Pre-register gates\n",
        "- Pass: T3 mean r168 CI_lo>0 **and** uplift vs all conf4 ≥0.75pp with uplift CI_lo>0",
        "- Fail: effect vanishes after OLS residual of r168 on r4\n",
        "## Form verdicts\n",
    ]

    for r in results:
        pt = r["p_top"]
        lines.append(f"### {r['form']} → **{r['verdict']}**\n")
        lines.append(f"- {line(pt)}")
        lines.append(f"- {line(r['p_base'])}")
        if np.isfinite(r["uplift"]):
            lines.append(
                f"- uplift T3−all: {r['uplift']*100:.2f}% CI[{r['uplift_lo']*100:.2f},{r['uplift_hi']*100:.2f}] "
                f"(need ≥{UPLIFT_MIN*100:.2f}pp & CI_lo>0)"
            )
        if np.isfinite(r["resid_uplift"]):
            lines.append(
                f"- residual (r168~r4) T3 mean: {r['resid_mean_T3']*100:.2f}% "
                f"CI[{r['resid_ci_lo']*100:.2f},{r['resid_ci_hi']*100:.2f}]"
            )
            lines.append(
                f"- residual uplift T3−all: {r['resid_uplift']*100:.2f}% "
                f"CI[{r['resid_uplift_lo']*100:.2f},{r['resid_uplift_hi']*100:.2f}] "
                f"survives={r['resid_survives']}"
            )
        lines.append("")

    lines.append("## Full packs\n")
    for p in packs:
        lines.append(f"- {line(p)}")

    lines.append("\n## Descriptive IC (Spearman)\n")
    lines.append(f"- speed(−hours) vs r168: {ic_h:.3f} · vs r4: {ic_h_r4:.3f} · vs resid: {ic_h_res:.3f}")
    lines.append(f"- mfe_12h vs r168: {ic_m:.3f} · vs r4: {ic_m_r4:.3f} · vs resid: {ic_m_res:.3f}")

    lines.append("\n## Lead read\n")
    for r in results:
        lines.append(
            f"- **{r['form']}**: {r['verdict']} · T3 mean={r['p_top']['mean']*100 if r['p_top']['n'] else float('nan'):.2f}% "
            f"uplift={r['uplift']*100 if np.isfinite(r['uplift']) else float('nan'):.2f}pp "
            f"resid_uplift={r['resid_uplift']*100 if np.isfinite(r['resid_uplift']) else float('nan'):.2f}pp"
        )
    lines.append(
        f"\n- **Overall: {overall}** — size/rank layer candidate only if S0_PASS; "
        "no wiring / no GO claim from this script."
    )
    lines.append(f"\n明细：`{OUT_CSV.name}`\n")

    text = "\n".join(lines)
    OUT.write_text(text, encoding="utf-8")
    print(text)
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
