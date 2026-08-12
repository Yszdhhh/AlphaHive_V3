r"""226 — s014 SPARSE funding harvest S0 (exploratory, not CS_MN).

NOT s018 every-8h cross-section. Sparse: only extreme positive funding episodes.

Pre-registered test (see report header):
  1. Universe: alts with funding parquet; exclude BTC/ETH
  2. Drop is_capped=True (funding_semantics)
  3. Signal: rate > 0 and |rate| >= p95 of that symbol history
  4. Hold 1 settlement (~8h) OR until rate sign flips (max 3 settlements)
  5. Split funding PnL vs price PnL; costs 16.2bps / 27bps RT open/close
  6. Time split pre/post 2025-01
  7. n episodes, concentration by symbol

No look-ahead on entry: signal uses rate at settlement t; enter next 1h open;
earn subsequent funding settlements while short; price from entry→exit open.

Usage:
  python scripts/226_s014_sparse_s0.py
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from harness.lib.data_registry import paths  # noqa: E402
from harness.lib.funding_semantics import (  # noqa: E402
    annotate_series,
    load_binance_funding_parquet,
    load_measurement_config,
    settlement_hours,
)
from harness.lib.klines_store import load_klines  # noqa: E402

OUT_MD = ROOT / "reports" / "s014_sparse_s0.md"
OUT_CSV = ROOT / "reports" / "s014_sparse_s0_trades.csv"

EXCLUDE = {"BTCUSDT", "ETHUSDT"}
# stablecoin / special — optional soft exclude (keep in panel but tag)
SOFT_SKIP = {
    "USDCUSDT",
    "TUSDUSDT",
    "BUSDUSDT",
    "FDUSDUSDT",
    "USDPUSDT",
    "EURUSDT",
}
PCTL = 0.95
MIN_HIST = 60  # min uncapped obs before p95 usable
MAX_HOLD = 3  # settlements
# costs: round-trip on open/close (task wording)
COST_REAL_RT = 0.00162  # 16.2 bps
COST_PESS_RT = 0.0027  # 27 bps
SPLIT_MS = int(pd.Timestamp("2025-01-01", tz="UTC").timestamp() * 1000)
SEED = 20260812
HOUR_MS = 3_600_000


def funding_dir() -> Path:
    return Path(str(paths.binance_free.raw_1h)).parent / "history" / "funding"


def next_open_px(ts_arr: np.ndarray, open_arr: np.ndarray, t_ms: int) -> float:
    """First bar open strictly after settlement timestamp t_ms."""
    i = int(np.searchsorted(ts_arr, t_ms, side="right"))
    if i >= len(ts_arr):
        return float("nan")
    return float(open_arr[i])


def open_at_or_after(ts_arr: np.ndarray, open_arr: np.ndarray, t_ms: int) -> float:
    i = int(np.searchsorted(ts_arr, t_ms, side="left"))
    if i >= len(ts_arr):
        return float("nan")
    return float(open_arr[i])


def boot_mean_ci(x: np.ndarray, n_boot: int = 800) -> tuple[float, float, float]:
    x = x[np.isfinite(x)]
    if len(x) < 8:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(SEED)
    boots = [float(np.mean(rng.choice(x, size=len(x), replace=True))) for _ in range(n_boot)]
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return float(np.mean(x)), float(lo), float(hi)


def summarize_trades(df: pd.DataFrame, name: str) -> dict:
    if df is None or len(df) == 0:
        return {"name": name, "n": 0}
    g = df["gross"].to_numpy(float)
    f = df["fund_pnl"].to_numpy(float)
    p = df["price_pnl"].to_numpy(float)
    n16 = df["net16"].to_numpy(float)
    n27 = df["net27"].to_numpy(float)
    m_g, lo_g, hi_g = boot_mean_ci(g)
    m_n27, lo_n27, hi_n27 = boot_mean_ci(n27)
    # concentration on |gross| mass (stable when total gross negative)
    by_sym = df.groupby("symbol")["gross"].sum()
    abs_mass = float(by_sym.abs().sum())
    if abs_mass > 0:
        top5_share = float(by_sym.abs().nlargest(5).sum() / abs_mass)
        w = by_sym.abs() / abs_mass
        hhi = float((w ** 2).sum())
    else:
        top5_share = float("nan")
        hhi = float("nan")
    # also n-share concentration (episodes)
    n_by = df.groupby("symbol").size()
    n_top5 = float(n_by.nlargest(5).sum() / n_by.sum()) if n_by.sum() > 0 else float("nan")
    return {
        "name": name,
        "n": int(len(df)),
        "n_sym": int(df["symbol"].nunique()),
        "mean_fund": float(np.nanmean(f)),
        "mean_price": float(np.nanmean(p)),
        "mean_gross": m_g,
        "med_gross": float(np.nanmedian(g)),
        "ci_gross": (lo_g, hi_g),
        "mean_net16": float(np.nanmean(n16)),
        "mean_net27": m_n27,
        "ci_net27": (lo_n27, hi_n27),
        "sum_fund": float(np.nansum(f)),
        "sum_price": float(np.nansum(p)),
        "sum_gross": float(np.nansum(g)),
        "pos_gross": float(np.mean(g > 0)),
        "pos_net27": float(np.mean(n27 > 0)),
        "mean_hold": float(df["n_hold"].mean()),
        "mean_entry_rate": float(df["entry_rate"].mean()),
        "top5_gross_share": top5_share,
        "top5_n_share": n_top5,
        "sym_hhi": hhi,
        "top_symbols": by_sym.nlargest(8).to_dict(),
        "worst_symbols": by_sym.nsmallest(5).to_dict(),
    }


def run_symbol(
    sym: str,
    fund_path: Path,
    cfg: dict,
    settle_h: int,
    hold_mode: str,
) -> list[dict]:
    """hold_mode: 'fixed1' | 'until_flip' (max MAX_HOLD)."""
    try:
        raw = load_binance_funding_parquet(fund_path)
    except Exception:
        return []
    if len(raw) < MIN_HIST:
        return []
    ann = annotate_series(raw["rate_decimal"], unit="decimal", cfg=cfg)
    df = raw.copy()
    df["is_capped"] = ann["is_capped"].to_numpy()
    df["rate"] = pd.to_numeric(df["rate_decimal"], errors="coerce")
    df = df.dropna(subset=["timestamp", "rate"]).sort_values("timestamp").reset_index(drop=True)
    # model-safe rates: capped → NaN for threshold & signal
    df["rate_model"] = np.where(df["is_capped"], np.nan, df["rate"])

    # full-history p95 of |uncapped rate| (as pre-reg: "symbol history")
    unc = df["rate_model"].dropna()
    if len(unc) < MIN_HIST:
        return []
    thr = float(unc.abs().quantile(PCTL))
    if not np.isfinite(thr) or thr <= 0:
        return []

    try:
        kl = load_klines(sym, source="auto")
    except FileNotFoundError:
        return []
    if len(kl) < 50:
        return []
    ts_kl = kl["open_time"].to_numpy(dtype=np.int64)
    open_kl = kl["open"].to_numpy(dtype=float)

    rates = df["rate"].to_numpy(float)
    ts_f = df["timestamp"].to_numpy(dtype=np.int64)
    capped = df["is_capped"].to_numpy(bool)
    rate_model = df["rate_model"].to_numpy(float)

    trades: list[dict] = []
    i = 0
    n = len(df)
    while i < n - 1:
        r = rate_model[i]
        if not np.isfinite(r) or r <= 0 or abs(r) < thr or capped[i]:
            i += 1
            continue
        # signal at settlement i → enter after ts_f[i]
        t_sig = int(ts_f[i])
        px0 = next_open_px(ts_kl, open_kl, t_sig)
        if not np.isfinite(px0) or px0 <= 0:
            i += 1
            continue

        # hold subsequent settlements: earn rates at i+1, i+2, ...
        # exit when next rate would be non-positive (sign flip) or max hold
        hold_idx: list[int] = []
        fund_pnl = 0.0
        j = i + 1
        while j < n and len(hold_idx) < MAX_HOLD:
            # if capped at j, skip earning that print but still advance? treat as unknown → exit
            if capped[j] or not np.isfinite(rates[j]):
                break
            if hold_mode == "until_flip" and rates[j] <= 0:
                # sign flip: do not hold through negative; exit before this settlement
                break
            # short earns +rate when rate>0; pays when rate<0
            # position held into settlement j → funding = -position * rate = +rate for short
            fund_pnl += float(rates[j])  # short, position=-1 → receive when rate>0
            hold_idx.append(j)
            if hold_mode == "fixed1":
                break
            # fixed max already by while; for until_flip continue while rate>0
            if rates[j] <= 0:
                break
            j += 1

        if not hold_idx:
            i += 1
            continue

        t_exit_settle = int(ts_f[hold_idx[-1]])
        # exit after last earned settlement
        px1 = next_open_px(ts_kl, open_kl, t_exit_settle)
        if not np.isfinite(px1) or px1 <= 0:
            i += 1
            continue

        # short price pnl
        price_pnl = -(px1 / px0 - 1.0)
        gross = fund_pnl + price_pnl
        n_hold = len(hold_idx)
        trades.append(
            {
                "symbol": sym,
                "t_signal": t_sig,
                "t_exit": t_exit_settle,
                "entry_rate": float(r),
                "thr": thr,
                "n_hold": n_hold,
                "fund_pnl": fund_pnl,
                "price_pnl": price_pnl,
                "gross": gross,
                "net16": gross - COST_REAL_RT,
                "net27": gross - COST_PESS_RT,
                "hold_mode": hold_mode,
                "last_hold_rate": float(rates[hold_idx[-1]]),
            }
        )
        # non-overlapping: jump past last held settlement
        i = hold_idx[-1] + 1

    return trades


def verdict_of(s: dict) -> str:
    if s.get("n", 0) < 80:
        return "UNDERPOWERED"
    n27 = s.get("mean_net27", float("nan"))
    fund = s.get("mean_fund", float("nan"))
    price = s.get("mean_price", float("nan"))
    lo = s.get("ci_net27", (float("nan"), float("nan")))[0]
    # hard fail: cost-after pessimistically ≤0 and not salvageable
    if np.isfinite(n27) and n27 <= 0 and np.isfinite(lo) and lo <= 0:
        # if fund edge clearly positive but costs kill → WEAK (mechanism hint) not pure FAIL
        if np.isfinite(fund) and fund > 0 and abs(price) > fund * 1.5 and price < 0:
            return "WEAK"  # price leg eats carry (classic graveyard pattern)
        if np.isfinite(fund) and fund <= 0:
            return "FAIL"
        return "WEAK"
    if np.isfinite(n27) and n27 > 0 and np.isfinite(lo) and lo > 0 and s.get("med_gross", 0) >= 0:
        return "S0_INTERESTING"
    if np.isfinite(n27) and n27 > 0:
        return "WEAK"
    if np.isfinite(s.get("mean_gross", float("nan"))) and s["mean_gross"] > 0 and n27 <= 0:
        return "WEAK"
    return "FAIL"


def fmt_bps(x: float) -> str:
    if not np.isfinite(x):
        return "nan"
    return f"{x * 1e4:.2f}"


def fmt_pct(x: float) -> str:
    if not np.isfinite(x):
        return "nan"
    return f"{x * 100:.3f}%"


def main() -> int:
    fdir = funding_dir()
    if not fdir.exists():
        print(f"MISSING {fdir}")
        return 1
    cfg = load_measurement_config()
    settle_h = settlement_hours(cfg=cfg)

    files = sorted(fdir.glob("*.parquet"))
    files = [f for f in files if f.stem not in EXCLUDE and f.stem not in SOFT_SKIP]
    print(f"funding files (alts): {len(files)} settle_h={settle_h}")

    rows_fixed: list[dict] = []
    rows_flip: list[dict] = []
    for k, fp in enumerate(files):
        sym = fp.stem
        t1 = run_symbol(sym, fp, cfg, settle_h, "fixed1")
        t2 = run_symbol(sym, fp, cfg, settle_h, "until_flip")
        rows_fixed.extend(t1)
        rows_flip.extend(t2)
        if (k + 1) % 15 == 0:
            print(f"  {k+1}/{len(files)} fixed={len(rows_fixed)} flip={len(rows_flip)}")

    df1 = pd.DataFrame(rows_fixed)
    df2 = pd.DataFrame(rows_flip)
    if len(df1) == 0 and len(df2) == 0:
        print("no trades")
        return 2

    # primary: until_flip max3 (matches pre-reg hold option); also report fixed1
    primary = df2 if len(df2) else df1
    primary_name = "until_flip_max3" if len(df2) else "fixed1"
    primary.to_csv(OUT_CSV, index=False)

    packs = []
    for name, d in [
        ("primary_" + primary_name, primary),
        ("fixed1_8h", df1),
        ("until_flip_max3", df2),
    ]:
        if len(d) == 0:
            continue
        packs.append(summarize_trades(d, name))
        packs.append(summarize_trades(d[d["t_signal"] < SPLIT_MS], name + "_pre2025"))
        packs.append(summarize_trades(d[d["t_signal"] >= SPLIT_MS], name + "_post2025"))

    # fund-only / price-only for primary (MN carry ideal ≈ fund - cost if hedged)
    s_pri = summarize_trades(primary, "primary")
    v_pri = verdict_of(s_pri)

    # also fund-only net (hedged ideal)
    if len(primary):
        fund_only = primary.copy()
        fund_only["gross"] = fund_only["fund_pnl"]
        fund_only["price_pnl"] = 0.0  # ideal hedge residual = 0 for this counterfactual
        fund_only["net16"] = fund_only["fund_pnl"] - COST_REAL_RT
        fund_only["net27"] = fund_only["fund_pnl"] - COST_PESS_RT
        s_fund = summarize_trades(fund_only, "fund_only_ideal_hedged")
        v_fund = verdict_of(s_fund)
    else:
        s_fund = {"n": 0}
        v_fund = "UNDERPOWERED"

    pre = summarize_trades(primary[primary["t_signal"] < SPLIT_MS], "pre")
    post = summarize_trades(primary[primary["t_signal"] >= SPLIT_MS], "post")
    same_dir_net27 = (
        pre.get("n", 0) >= 30
        and post.get("n", 0) >= 30
        and np.sign(pre.get("mean_net27", 0)) == np.sign(post.get("mean_net27", 0))
        and pre.get("mean_net27", 0) != 0
    )

    # expanding-threshold sensitivity (no full-sample thr look-ahead)
    # cheap recompute thr expanding
    rows_exp: list[dict] = []
    for fp in files:
        sym = fp.stem
        try:
            raw = load_binance_funding_parquet(fp)
            ann = annotate_series(raw["rate_decimal"], unit="decimal", cfg=cfg)
            df = raw.copy()
            df["is_capped"] = ann["is_capped"].to_numpy()
            df["rate"] = pd.to_numeric(df["rate_decimal"], errors="coerce")
            df = df.dropna(subset=["timestamp", "rate"]).sort_values("timestamp").reset_index(drop=True)
            df["rate_model"] = np.where(df["is_capped"], np.nan, df["rate"])
            try:
                kl = load_klines(sym, source="auto")
            except FileNotFoundError:
                continue
            ts_kl = kl["open_time"].to_numpy(dtype=np.int64)
            open_kl = kl["open"].to_numpy(dtype=float)
            rates = df["rate"].to_numpy(float)
            ts_f = df["timestamp"].to_numpy(dtype=np.int64)
            capped = df["is_capped"].to_numpy(bool)
            rate_model = df["rate_model"].to_numpy(float)
            abs_hist: list[float] = []
            i = 0
            n = len(df)
            while i < n - 1:
                if np.isfinite(rate_model[i]):
                    abs_hist.append(abs(float(rate_model[i])))
                r = rate_model[i]
                thr_e = float(np.quantile(abs_hist, PCTL)) if len(abs_hist) >= MIN_HIST else float("nan")
                if (
                    not np.isfinite(r)
                    or r <= 0
                    or not np.isfinite(thr_e)
                    or abs(r) < thr_e
                    or capped[i]
                ):
                    i += 1
                    continue
                t_sig = int(ts_f[i])
                px0 = next_open_px(ts_kl, open_kl, t_sig)
                if not np.isfinite(px0) or px0 <= 0:
                    i += 1
                    continue
                hold_idx = []
                fund_pnl = 0.0
                j = i + 1
                while j < n and len(hold_idx) < MAX_HOLD:
                    if capped[j] or not np.isfinite(rates[j]):
                        break
                    if rates[j] <= 0:
                        break
                    fund_pnl += float(rates[j])
                    hold_idx.append(j)
                    j += 1
                if not hold_idx:
                    i += 1
                    continue
                t_exit = int(ts_f[hold_idx[-1]])
                px1 = next_open_px(ts_kl, open_kl, t_exit)
                if not np.isfinite(px1) or px1 <= 0:
                    i += 1
                    continue
                price_pnl = -(px1 / px0 - 1.0)
                gross = fund_pnl + price_pnl
                rows_exp.append(
                    {
                        "symbol": sym,
                        "t_signal": t_sig,
                        "t_exit": t_exit,
                        "entry_rate": float(r),
                        "thr": thr_e,
                        "n_hold": len(hold_idx),
                        "fund_pnl": fund_pnl,
                        "price_pnl": price_pnl,
                        "gross": gross,
                        "net16": gross - COST_REAL_RT,
                        "net27": gross - COST_PESS_RT,
                        "hold_mode": "until_flip_expanding_p95",
                        "last_hold_rate": float(rates[hold_idx[-1]]),
                    }
                )
                i = hold_idx[-1] + 1
        except Exception as e:
            print("exp", sym, e)
    df_exp = pd.DataFrame(rows_exp)
    s_exp = summarize_trades(df_exp, "expanding_p95") if len(df_exp) else {"n": 0}
    v_exp = verdict_of(s_exp) if s_exp.get("n", 0) else "UNDERPOWERED"

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    def block(s: dict, v: str | None = None) -> list[str]:
        if s.get("n", 0) == 0:
            return [f"- **{s.get('name','?')}**: n=0"]
        tag = v if v else verdict_of(s)
        lo_g, hi_g = s.get("ci_gross", (float("nan"), float("nan")))
        lo_n, hi_n = s.get("ci_net27", (float("nan"), float("nan")))
        return [
            f"- **{tag}** · `{s['name']}` n={s['n']} symbols={s.get('n_sym','?')} "
            f"mean_hold={s.get('mean_hold', float('nan')):.2f}",
            f"  - fund/price/gross mean: {fmt_bps(s['mean_fund'])} / {fmt_bps(s['mean_price'])} / "
            f"{fmt_bps(s['mean_gross'])} bps",
            f"  - med_gross={fmt_bps(s.get('med_gross', float('nan')))} bps · "
            f"gross CI[{fmt_bps(lo_g)}, {fmt_bps(hi_g)}] · pos_gross={s.get('pos_gross', float('nan'))*100:.1f}%",
            f"  - net16.2={fmt_bps(s['mean_net16'])} bps · net27={fmt_bps(s['mean_net27'])} bps "
            f"CI[{fmt_bps(lo_n)}, {fmt_bps(hi_n)}] · pos_net27={s.get('pos_net27', float('nan'))*100:.1f}%",
            f"  - sum fund/price/gross: {fmt_pct(s['sum_fund'])} / {fmt_pct(s['sum_price'])} / {fmt_pct(s['sum_gross'])}",
            f"  - top5 |gross| share={s.get('top5_gross_share', float('nan'))*100:.1f}% · "
            f"top5 n-share={s.get('top5_n_share', float('nan'))*100:.1f}% · "
            f"HHI={s.get('sym_hhi', float('nan')):.3f}",
        ]

    lines = [
        "# s014 SPARSE funding harvest — S0 exploratory",
        "",
        f"- date: {now}",
        f"- script: `scripts/226_s014_sparse_s0.py`",
        f"- funding: `{fdir}` ({len(files)} alts, excl BTC/ETH)",
        f"- prices: `harness.lib.klines_store` auto (binance history preferred)",
        f"- semantics: `is_capped` excluded; unit decimal per settlement",
        f"- **≠ s018 CS_MN** · **≠ s005 direction** · exploratory · **no GO / no historical_pass**",
        "",
        "## Pre-registered test (locked before run)",
        "",
        "1. Universe: alts with funding parquet; exclude BTC/ETH",
        "2. Filter `is_capped=True` out (not true pressure)",
        "3. Signal: `rate > 0` and `|rate| >= p95` of that symbol history (short-to-earn only)",
        "4. Hold: 1 settlement (~8h) **or** until rate sign flips (max 3 settlements) — primary = until_flip max3",
        "5. Split funding PnL vs price PnL; costs **16.2bps** and **27bps** round-trip on open/close once per episode",
        "6. Time split pre/post 2025-01",
        "7. Report n episodes + concentration by symbol",
        "",
        "### Execution semantics (no entry look-ahead)",
        "",
        "- Observe rate at settlement `t` → if extreme positive, **enter short at next 1h open after t**",
        "- Earn funding on **subsequent** settlements while short (not the signal print)",
        "- Exit after last held settlement’s next open",
        "- Unhedged short book (price risk fully visible). Ideal s014 MN ≈ fund_only − cost if basis≈0.",
        "- Graveyard note: `funding_level` died on turnover; this test is **sparse** (few episodes) not continuous.",
        "",
        f"## Primary verdict: **{v_pri}**",
        "",
        f"Primary book: **{primary_name}** (unhedged short + funding)",
        "",
        "### Primary summary",
        "",
    ]
    lines.extend(block(s_pri, v_pri))
    lines.append("")
    lines.append("### Ideal hedged (fund_only − RT cost)")
    lines.append("")
    lines.extend(block(s_fund, v_fund))
    lines.append("")
    lines.append("### Expanding p95 sensitivity (stricter causal thr)")
    lines.append("")
    lines.extend(block(s_exp, v_exp))
    lines.append("")
    lines.append("### Time split (primary unhedged)")
    lines.append("")
    lines.extend(block(pre))
    lines.extend(block(post))
    lines.append(f"- same-direction net27 pre/post: **{same_dir_net27}**")
    lines.append("")
    lines.append("### Hold-mode comparison")
    lines.append("")
    for p in packs:
        if p["name"].endswith("pre2025") or p["name"].endswith("post2025"):
            continue
        lines.extend(block(p))
    lines.append("")
    lines.append("### Concentration (primary)")
    lines.append("")
    if s_pri.get("top_symbols"):
        lines.append("Best sum_gross:")
        for sym, gsum in list(s_pri["top_symbols"].items())[:8]:
            lines.append(f"- {sym}: sum_gross={gsum*100:.3f}%")
        if s_pri.get("worst_symbols"):
            lines.append("Worst sum_gross:")
            for sym, gsum in list(s_pri["worst_symbols"].items())[:5]:
                lines.append(f"- {sym}: sum_gross={gsum*100:.3f}%")
        n_by = primary.groupby("symbol").size().sort_values(ascending=False)
        lines.append("Most episodes:")
        for sym, cnt in n_by.head(8).items():
            lines.append(f"- {sym}: n={int(cnt)} ({100*cnt/len(primary):.1f}%)")
    else:
        lines.append("- n/a")
    lines.append("")
    lines.append("## Red lines / interpretation")
    lines.append("")
    reds = []
    if s_pri.get("n", 0) < 80:
        reds.append(f"n={s_pri.get('n',0)} < 80 → UNDERPOWERED for strong claim")
    if s_pri.get("mean_net27", 0) <= 0:
        reds.append("mean net27 ≤ 0 (unhedged, 27bps RT)")
    if s_pri.get("mean_fund", 0) > 0 and s_pri.get("mean_price", 0) < 0:
        if abs(s_pri["mean_price"]) > abs(s_pri["mean_fund"]):
            reds.append("price leg magnitude > funding and negative (s018-like eat-carry)")
    if s_pri.get("top5_n_share") and s_pri["top5_n_share"] > 0.5:
        reds.append(f"top5 symbols share {s_pri['top5_n_share']*100:.0f}% of episodes → concentration risk")
    if s_fund.get("mean_net27", 0) <= 0 and s_fund.get("n", 0) >= 80:
        reds.append("even fund_only − 27bps RT ≤ 0 → sparse edge smaller than RT friction")
    if not reds:
        reds.append("no automatic red line fired (still not GO)")
    for r in reds:
        lines.append(f"- {r}")
    lines.append("")
    lines.append("## Verdict rules used")
    lines.append("")
    lines.append("- `S0_INTERESTING`: n≥80, mean net27>0, bootstrap CI_lo(net27)>0, med gross≥0")
    lines.append("- `WEAK`: positive gross or fund hint but costs/price leg kill net, or unstable")
    lines.append("- `FAIL`: fund edge ≤0 and net≤0 with adequate n")
    lines.append("- `UNDERPOWERED`: n<80")
    lines.append("- **Does not claim GO or historical_pass**")
    lines.append("")
    lines.append("## Artifacts")
    lines.append("")
    lines.append(f"- trades: `{OUT_CSV}`")
    lines.append(f"- report: `{OUT_MD}`")
    lines.append("")
    lines.append("## Next (only if INTERESTING)")
    lines.append("")
    lines.append("- Do **not** promote to S1 without Owner; do **not** revive continuous funding_level")
    lines.append("- If only fund_only looks good: need real spot–perp hedge residual study")
    lines.append("- If WEAK/FAIL: keep in exploratory; do not modify s018/s005")
    lines.append("")

    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\nwrote {OUT_MD}")
    print(f"verdict={v_pri} n={s_pri.get('n')} net27_bps={fmt_bps(s_pri.get('mean_net27', float('nan')))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
