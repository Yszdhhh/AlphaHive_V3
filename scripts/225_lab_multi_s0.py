r"""225 — 实验室多线 S0（binance 全历史，exploratory，不宣布 GO）。

避雷：不测 funding 方向/s018 截面猛调仓/单特征极值/净流入换皮。

线：
  A) wash_cvd 在 binance history 复测（主线数据源迁移）
  B) +4h 确认 / +放量 调制
  C) 低流动性层
  D) 成本后（27bps RT / 16.2bps RT）
  E) s014 稀疏：|funding| 极端且 uncapped → 空该币 1 结算（记 funding vs price）
  F) 相对洗盘：alt ret_24h << BTC ret_24h 且 wash_cvd

输出：reports/lab_multi_s0_225.md
用法：python scripts/225_lab_multi_s0.py [--max-symbols 40]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from harness.lib.data_registry import paths  # noqa: E402
from harness.lib.funding_semantics import annotate_series, load_binance_funding_parquet  # noqa: E402
from harness.lib.klines_store import load_klines  # noqa: E402

OUT = ROOT / "reports" / "lab_multi_s0_225.md"
HOUR = 3_600_000
SEED = 20260812
COST_PESS = 0.0027 * 2
COST_REAL = 0.00162 * 2
WASH_Z = -2.0
WASH_RET = -8.0
SETTLE_CVD = 2.0
COOLDOWN_H = 72


def rolling_z(s: pd.Series, w: int = 720) -> pd.Series:
    m = s.rolling(w, min_periods=max(w // 2, 24)).mean()
    sd = s.rolling(w, min_periods=max(w // 2, 24)).std()
    return (s - m) / sd.where(sd > 0)


def build_ctx(sym: str) -> pd.DataFrame | None:
    try:
        df = load_klines(sym, source="auto")
    except FileNotFoundError:
        return None
    if len(df) < 900:
        return None
    # need taker for CVD approx
    # reload full parquet for taker cols
    from harness.lib.klines_store import resolve_path

    p = resolve_path(sym, "auto")
    raw = pd.read_parquet(p)
    raw["open_time"] = pd.to_numeric(raw.get("open_time", raw.get("t")), errors="coerce")
    raw = raw.dropna(subset=["open_time"]).sort_values("open_time")
    raw = raw.drop_duplicates("open_time", keep="last")
    t = raw["open_time"].astype("int64")
    c = pd.to_numeric(raw["close"], errors="coerce")
    qv = pd.to_numeric(raw.get("quote_volume", raw.get("qv")), errors="coerce")
    tb = pd.to_numeric(
        raw.get("taker_buy_quote_vol", raw.get("taker_buy_quote_volume", raw.get("tbqv"))),
        errors="coerce",
    )
    idx = pd.Index(t.to_numpy())
    close = pd.Series(c.to_numpy(), index=idx).replace([np.inf, -np.inf], np.nan)
    med = close.rolling(720, min_periods=360).median()
    ratio = close / med.replace(0, np.nan)
    close = close.where((ratio >= 0.02) & (ratio <= 50))
    out = pd.DataFrame(index=close.index)
    out["close"] = close
    out["ret_24h"] = close.pct_change(24) * 100.0
    out["ret_4h"] = close.pct_change(4) * 100.0
    out["price_z"] = rolling_z(close)
    if tb is not None and qv is not None and tb.notna().any():
        flow = (2 * tb.to_numpy() - qv.to_numpy())
        cvd = pd.Series(flow, index=idx).fillna(0).cumsum()
        out["cvd_z"] = rolling_z(cvd.reindex(out.index))
        out["cvd_div"] = out["price_z"] - out["cvd_z"]
    else:
        out["cvd_div"] = np.nan
    out["qv24"] = pd.Series(qv.to_numpy(), index=idx).reindex(out.index).rolling(24).sum()
    out["qv24_med"] = out["qv24"].rolling(720, min_periods=24).median()
    out["vol_ratio"] = out["qv24"] / out["qv24_med"].replace(0, np.nan)
    return out.dropna(subset=["close", "ret_24h", "price_z"])


def fwd_ret(close: pd.Series, ts: int, h: int) -> float:
    idx = close.index.to_numpy(dtype=np.int64)
    c = close.to_numpy(dtype=float)
    i0 = int(np.searchsorted(idx, ts, side="right") - 1)
    if i0 < 0:
        return float("nan")
    target = ts + h * HOUR
    i1 = int(np.searchsorted(idx, target, side="right") - 1)
    if i1 <= i0 or i1 >= len(c):
        return float("nan")
    if not np.isfinite(c[i0]) or c[i0] <= 0 or not np.isfinite(c[i1]):
        return float("nan")
    return float(c[i1] / c[i0] - 1.0)


def boot_ci(x: np.ndarray, n: int = 600) -> tuple[float, float, float]:
    x = x[np.isfinite(x)]
    if len(x) < 5:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(SEED)
    boots = [float(np.mean(rng.choice(x, len(x), True))) for _ in range(n)]
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return float(np.mean(x)), float(lo), float(hi)


def detect_wash(ctx: pd.DataFrame) -> list[dict]:
    events = []
    last = None
    axis = ctx.index.to_numpy(dtype=np.int64)
    for i, ts in enumerate(axis):
        pz = ctx["price_z"].iloc[i]
        r24 = ctx["ret_24h"].iloc[i]
        if not (np.isfinite(pz) and np.isfinite(r24)):
            continue
        wash = (pz < WASH_Z) or (r24 < WASH_RET)
        if not wash:
            continue
        if last is not None and (ts - last) < COOLDOWN_H * HOUR:
            continue
        cvd = ctx["cvd_div"].iloc[i]
        conf_cvd = np.isfinite(cvd) and cvd > SETTLE_CVD
        # 4h confirm: next complete bar ret_4h after event > 0 (use future - careful: for label use asof after 4h)
        # entry at ts, confirm uses bars after - for research use known 4h forward return >0 as filter (same as E18 spirit)
        events.append(
            {
                "ts": int(ts),
                "price_z": float(pz),
                "ret_24h": float(r24),
                "cvd_div": float(cvd) if np.isfinite(cvd) else np.nan,
                "conf_cvd": bool(conf_cvd),
                "vol_ratio": float(ctx["vol_ratio"].iloc[i]) if np.isfinite(ctx["vol_ratio"].iloc[i]) else np.nan,
                "qv24": float(ctx["qv24"].iloc[i]) if np.isfinite(ctx["qv24"].iloc[i]) else np.nan,
            }
        )
        last = int(ts)
    return events


def pack(name: str, rets: np.ndarray) -> dict:
    m, lo, hi = boot_ci(rets)
    r = rets[np.isfinite(rets)]
    return {
        "name": name,
        "n": int(len(r)),
        "mean": m,
        "med": float(np.median(r)) if len(r) else float("nan"),
        "ci_lo": lo,
        "ci_hi": hi,
        "pos": float(np.mean(r > 0)) if len(r) else float("nan"),
        "mean_net_27": float(np.mean(r - COST_PESS)) if len(r) else float("nan"),
        "mean_net_16": float(np.mean(r - COST_REAL)) if len(r) else float("nan"),
    }


def line(p: dict) -> str:
    if p["n"] == 0:
        return f"{p['name']}: n=0"
    return (
        f"{p['name']}: n={p['n']} mean={p['mean']*100:.2f}% med={p['med']*100:.2f}% "
        f"CI[{p['ci_lo']*100:.2f},{p['ci_hi']*100:.2f}] pos={p['pos']*100:.0f}% "
        f"net27={p['mean_net_27']*100:.2f}% net16={p['mean_net_16']*100:.2f}%"
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-symbols", type=int, default=45)
    args = ap.parse_args()

    with (ROOT / "config" / "universe.json").open(encoding="utf-8") as f:
        uni = [x["symbol"] for x in json.load(f)["symbols"]]
    base = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
    symbols = [s for s in uni if s not in base][: args.max_symbols]

    # BTC for relative
    btc = build_ctx("BTCUSDT")
    btc_ret = btc["ret_24h"] if btc is not None else None

    all_ev = []
    fund_dir = Path(str(paths.binance_free.raw_1h)).parent / "history" / "funding"

    for si, sym in enumerate(symbols):
        ctx = build_ctx(sym)
        if ctx is None:
            continue
        evs = detect_wash(ctx)
        close = ctx["close"]
        for e in evs:
            ts = e["ts"]
            r24 = fwd_ret(close, ts, 24)
            r72 = fwd_ret(close, ts, 72)
            r168 = fwd_ret(close, ts, 168)
            r4 = fwd_ret(close, ts, 4)
            conf4 = np.isfinite(r4) and r4 > 0
            # relative: event-time ret_24h of alt vs btc
            rel = np.nan
            if btc_ret is not None and ts in ctx.index:
                br = btc_ret.reindex(ctx.index).asof(ts) if hasattr(btc_ret, "asof") else np.nan
                try:
                    br = float(btc_ret.asof(ts)) if hasattr(btc_ret, "asof") else float("nan")
                except Exception:
                    br = float("nan")
                if np.isfinite(e["ret_24h"]) and np.isfinite(br):
                    rel = e["ret_24h"] - br
            all_ev.append(
                {
                    "symbol": sym,
                    **e,
                    "r24": r24,
                    "r72": r72,
                    "r168": r168,
                    "r4": r4,
                    "conf4": conf4,
                    "rel_ret24": rel,
                }
            )
        if (si + 1) % 10 == 0:
            print(f"ctx {si+1}/{len(symbols)} events={len(all_ev)}")

    ev = pd.DataFrame(all_ev)
    if len(ev) == 0:
        print("no events")
        return 2
    print(f"total wash events {len(ev)} symbols {ev.symbol.nunique()}")

    # --- A/B/C/D packs ---
    packs = []
    packs.append(pack("A_wash_all_r168", ev["r168"].to_numpy(float)))
    packs.append(pack("A_wash_all_r24", ev["r24"].to_numpy(float)))
    conf_cvd = ev[ev["conf_cvd"] == True]  # noqa: E712
    packs.append(pack("B_settle_cvd_r168", conf_cvd["r168"].to_numpy(float)))
    conf4 = ev[ev["conf4"] == True]  # noqa: E712
    packs.append(pack("B_conf4h_r168", conf4["r168"].to_numpy(float)))
    both = ev[(ev["conf_cvd"] == True) & (ev["conf4"] == True)]  # noqa: E712
    packs.append(pack("B_cvd_and_conf4_r168", both["r168"].to_numpy(float)))
    vol = ev[ev["vol_ratio"].fillna(0) >= 1.5]
    packs.append(pack("B_vol15_r168", vol["r168"].to_numpy(float)))
    # liquidity terciles by qv24
    q = ev["qv24"].replace(0, np.nan)
    if q.notna().sum() > 50:
        try:
            ev = ev.copy()
            ev["liq_bin"] = pd.qcut(q.rank(method="first"), 3, labels=["low", "mid", "high"])
            for lab in ["low", "mid", "high"]:
                packs.append(pack(f"C_liq_{lab}_r168", ev.loc[ev["liq_bin"] == lab, "r168"].to_numpy(float)))
        except Exception as e:
            print("liq bin fail", e)
    # episodes
    for name, lo, hi in [
        ("ep_2022", "2022-01-01", "2023-01-31"),
        ("ep_2023", "2023-02-01", "2024-05-31"),
        ("ep_2024", "2024-06-01", "2025-01-31"),
        ("ep_2025p", "2025-02-01", "2026-08-12"),
    ]:
        a = int(pd.Timestamp(lo, tz="UTC").timestamp() * 1000)
        b = int(pd.Timestamp(hi, tz="UTC").timestamp() * 1000)
        sub = ev[(ev["ts"] >= a) & (ev["ts"] <= b)]
        packs.append(pack(f"D_{name}_r168", sub["r168"].to_numpy(float)))

    # F relative wash: wash and alt underperformed BTC by 5pp on event day
    rel_ev = ev[ev["rel_ret24"].fillna(0) < -5]
    packs.append(pack("F_rel_under_btc_r168", rel_ev["r168"].to_numpy(float)))

    # --- E sparse funding short 1 period ---
    fund_rows = []
    for sym in symbols:
        fp = fund_dir / f"{sym}.parquet"
        if not fp.exists():
            continue
        try:
            raw = load_binance_funding_parquet(fp)
            ann = annotate_series(raw["rate_decimal"], unit="decimal")
            use = raw.loc[~ann["is_capped"].to_numpy()].copy()
            use["rate"] = use["rate_decimal"]
            if len(use) < 50:
                continue
            thr = use["rate"].abs().quantile(0.95)
            extreme = use[use["rate"].abs() >= thr]
            ctx = build_ctx(sym)
            if ctx is None:
                continue
            close = ctx["close"]
            for _, row in extreme.iterrows():
                ts = int(row["timestamp"])
                rate = float(row["rate"])
                # short: price pnl = -(fwd 8h); funding if rate>0 short earns +rate
                pr = fwd_ret(close, ts, 8)
                if not np.isfinite(pr):
                    continue
                price_pnl = -pr  # short
                fund_pnl = rate  # short receives funding when rate>0
                fund_rows.append(
                    {
                        "symbol": sym,
                        "ts": ts,
                        "rate": rate,
                        "price_pnl": price_pnl,
                        "fund_pnl": fund_pnl,
                        "gross": price_pnl + fund_pnl,
                        "net27": price_pnl + fund_pnl - COST_PESS,
                    }
                )
        except Exception as e:
            print("fund", sym, e)
    fdf = pd.DataFrame(fund_rows)
    if len(fdf):
        packs.append(pack("E_sparse_fund_short_gross", fdf["gross"].to_numpy(float)))
        packs.append(pack("E_sparse_fund_only", fdf["fund_pnl"].to_numpy(float)))
        packs.append(pack("E_sparse_price_only", fdf["price_pnl"].to_numpy(float)))
        packs.append(pack("E_sparse_net27", fdf["net27"].to_numpy(float)))

    # verdict helpers
    def tag(p: dict) -> str:
        if p["n"] < 80:
            return "UNDERPOWERED"
        if np.isfinite(p["ci_lo"]) and p["ci_lo"] > 0 and p["med"] >= 0:
            return "S0_INTERESTING"
        if np.isfinite(p["mean"]) and p["mean"] > 0 and p["med"] >= 0:
            return "S0_WEAK_POS"
        return "S0_WEAK_OR_NEG"

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"# 225 实验室多线 S0（binance 全历史）\n",
        f"- date: {now}",
        f"- symbols: {len(symbols)} · wash events: {len(ev)} · fund events: {len(fdf) if len(fdf) else 0}",
        f"- **exploratory / development；不宣布 GO / historical_pass**",
        f"- 避雷：funding 方向族 / s018 CS_MN / 单特征极值 / 净流入\n",
        "## 结果\n",
    ]
    for p in packs:
        lines.append(f"- **{tag(p)}** · {line(p)}")

    # major findings
    lines.append("\n## Lead 粗读\n")
    a = next(p for p in packs if p["name"] == "A_wash_all_r168")
    b = next((p for p in packs if p["name"] == "B_cvd_and_conf4_r168"), None)
    e = next((p for p in packs if p["name"] == "E_sparse_net27"), None)
    lines.append(
        f"- 主线 wash 全样本 r168: n={a['n']} mean={a['mean']*100:.2f}% CI=[{a['ci_lo']*100:.2f},{a['ci_hi']*100:.2f}] → {tag(a)}"
    )
    if b:
        lines.append(
            f"- CVD settle + 4h confirm: n={b['n']} mean={b['mean']*100:.2f}% → {tag(b)}"
        )
    if e:
        lines.append(
            f"- 稀疏 funding 空 1 期 net27: n={e['n']} mean={e['mean']*100:.2f}% → {tag(e)}"
        )
    lines.append(
        "\n## 下一步\n"
        "- S0_INTERESTING 才考虑写 alpha_card / 进 S1\n"
        "- UNDERPOWERED 扩样本或关\n"
        "- 前向影子仍是最终法庭\n"
    )
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    # save events
    ev.to_csv(ROOT / "reports" / "lab_multi_s0_225_events.csv", index=False)
    if len(fdf):
        fdf.to_csv(ROOT / "reports" / "lab_multi_s0_225_funding.csv", index=False)
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
