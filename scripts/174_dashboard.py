"""174_dashboard.py — 日看板：净值 + BTC 周期 + 宏观 + 静态 HTML。

每日 09:10 任务。输出 reports/dashboard/dashboard.png 与 index.html。
不启服务：打开 index.html 即可。不把 D 回填净值当主曲线。

用法：python scripts/174_dashboard.py
"""
from __future__ import annotations

import html
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from harness.lib.data_registry import health_report, paths  # noqa: E402
from harness.lib.klines_store import load_klines, to_datetime_index  # noqa: E402

TZ_CN = timezone(timedelta(hours=8))
REPORTS = PROJECT_ROOT / "reports"
OUT_DIR = REPORTS / "dashboard"
# 六本账：A/B/C 旧三本 + C_path72 + D 前向；D 回填虚线（非前向）
EQ_MAIN = [
    ("A", "paper_equity_A.csv", "A 混合", "#1f77b4", "-"),
    ("B", "paper_equity_B.csv", "B 风控", "#ff7f0e", "-"),
    ("C", "paper_equity_C.csv", "C 确认168h", "#2ca02c", "-"),
    ("A_wash", "paper_equity_A_wash.csv", "A·wash 法庭", "#17becf", "--"),
    ("C_path72", "paper_equity_C_path72.csv", "C_path72（新）", "#d62728", "-"),
    ("D_forward", "paper_equity_D_forward.csv", "D 前向（新）", "#9467bd", "-"),
]


def load_equity() -> dict[str, pd.Series]:
    out = {}
    for key, fname, *_rest in EQ_MAIN:
        p = REPORTS / fname
        if p.exists():
            s = pd.to_numeric(pd.read_csv(p)["equity"], errors="coerce").dropna()
            if len(s):
                out[key] = s
    return out


def _plot_equity(ax, s: pd.Series, label: str, color: str, ls: str, xmax: int) -> None:
    y = s.to_numpy()
    if len(y) <= 1:
        ax.plot([0, max(xmax - 1, 1)], [float(y[0]), float(y[0])],
                label=label, color=color, ls=ls, linewidth=2.0 if "新" in label else 1.3)
        return
    lw = 2.2 if "新" in label else 1.3
    ax.plot(range(len(y)), y, label=label, color=color, ls=ls, linewidth=lw)


def load_btc() -> tuple[pd.Series, pd.Series]:
    df = to_datetime_index(load_klines("BTCUSDT"))
    daily = df["close"].resample("1D").last().dropna()
    daily.index = daily.index.tz_localize(None)
    ma200 = daily.rolling(200, min_periods=120).mean()
    mayer = daily / ma200.replace(0, np.nan)
    return daily, mayer


def load_macro() -> dict[str, pd.Series]:
    out: dict[str, pd.Series] = {}
    macro_root = Path(str(paths.coinglass.macro))
    for name, fname in (("VIX", "VIX.parquet"), ("SP500", "SP500.parquet")):
        p = macro_root / fname
        if not p.exists():
            continue
        try:
            df = pd.read_parquet(p)
            if isinstance(df.index, pd.DatetimeIndex):
                val = df["close"] if "close" in df.columns else df.iloc[:, 0]
                idx = pd.DatetimeIndex(df.index).tz_localize(None)
            else:
                date_col = "date" if "date" in df.columns else df.columns[0]
                val_col = next(c for c in df.columns if c not in (date_col, "index"))
                val = df[val_col]
                idx = pd.to_datetime(df[date_col])
            s = pd.Series(pd.to_numeric(val, errors="coerce").to_numpy(), index=idx)
            out[name] = s.dropna().sort_index()
        except Exception:  # noqa: BLE001
            continue
    return out


def _fwd_counts() -> dict:
    p = REPORTS / "forward_replay_returns.csv"
    if not p.exists():
        return {"n": 0, "wash": 0, "bear": 0, "ret24_wash": "—"}
    df = pd.read_csv(p)
    trig = df["trigger"].astype(str) if "trigger" in df.columns else pd.Series([""] * len(df))
    wash = df[trig == "wash_cvd"]
    r = pd.to_numeric(wash["ret_24h"], errors="coerce") if "ret_24h" in wash.columns else pd.Series(dtype=float)
    r = r[np.isfinite(r)]
    return {
        "n": len(df),
        "wash": int((trig == "wash_cvd").sum()),
        "bear": int((trig == "cvd_bear_divergence").sum()),
        "ret24_wash": f"{float(r.mean()):+.2f}%" if len(r) else "—",
    }


def _last_equity(fname: str) -> str:
    p = REPORTS / fname
    if not p.exists():
        return "—"
    s = pd.to_numeric(pd.read_csv(p)["equity"], errors="coerce").dropna()
    return f"${float(s.iloc[-1]):.0f}" if len(s) else "—"


def _d_split() -> tuple[int, int, float]:
    p = REPORTS / "paper_positions_D.csv"
    if not p.exists():
        return 0, 0, 0.0
    df = pd.read_csv(p)
    ts = pd.to_numeric(df["timestamp_ms"], errors="coerce")
    cut = int(pd.Timestamp("2026-08-09", tz="UTC").timestamp() * 1000)
    fwd = df[ts >= cut]
    pnl = pd.to_numeric(fwd["pnl_net"], errors="coerce").fillna(0.0)
    return int((ts < cut).sum()), len(fwd), float(pnl.sum())


def _health_bad() -> int:
    try:
        return sum(1 for k, r in health_report().items()
                   if r.get("stale") and k not in (
                       "coinglass_klines", "coinglass_liquidation", "binance_klines_history"))
    except Exception:  # noqa: BLE001
        return -1


def _cockpit_banner() -> str:
    brief_p = REPORTS / "decision_support" / "latest_brief.json"
    cockpit_p = OUT_DIR / "cockpit.html"
    label = "尚未生成"
    extra = ""
    if brief_p.exists():
        try:
            d = json.loads(brief_p.read_text(encoding="utf-8"))
            gate = d.get("risk_gate") or {}
            exp = d.get("summary_exposure") or {}
            label = str(gate.get("label") or label)
            extra = (
                f" · 净多敞口 {float(exp.get('net_directional_crypto_long') or 0)*100:.0f}%"
                f" · 对冲 {float(exp.get('paired_hedge_gross') or 0)*100:.0f}%"
            )
        except Exception:  # noqa: BLE001
            pass
    link = '<a href="cockpit.html"><b>打开主观×量化辅助决策驾驶舱 →</b></a>' if cockpit_p.exists() or brief_p.exists() else "cockpit.html（待生成）"
    return (
        '<div style="background:#16202a;border:1px solid #2e4359;padding:10px 14px;margin:10px 0;border-radius:6px">'
        f'🧭 <b>全天候四袖 × 主观情报决策驾驶舱</b>：{html.escape(label)}{html.escape(extra)} · {link}'
        "</div>"
    )


def write_html(eq: dict[str, pd.Series], counts: dict) -> Path:
    now = datetime.now(TZ_CN)
    dev_n, fwd_n, fwd_pnl = _d_split()
    banner_html = _cockpit_banner()
    rows = []
    fp = REPORTS / "forward_replay_returns.csv"
    if fp.exists():
        df = pd.read_csv(fp)
        if "timestamp_ms" in df.columns:
            df = df.sort_values("timestamp_ms", ascending=False).head(12)
        for _, r in df.iterrows():
            ts = r.get("timestamp_ms", "")
            try:
                tss = pd.Timestamp(int(ts), unit="ms", tz="UTC").strftime("%m-%d %H:%M")
            except Exception:  # noqa: BLE001
                tss = str(ts)
            ret = r.get("ret_24h", "")
            try:
                rv = float(ret)
                ret_s = f"{rv:+.2f}" if np.isfinite(rv) else "—"
            except (TypeError, ValueError):
                ret_s = "—"
            rows.append(
                "<tr>"
                f"<td>{html.escape(str(r.get('trigger', '')))}</td>"
                f"<td>{html.escape(str(r.get('symbol', '')))}</td>"
                f"<td>{html.escape(tss)}</td>"
                f"<td>{html.escape(ret_s)}</td>"
                "</tr>"
            )
    page = f"""<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AlphaHive 日看板</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:1080px;margin:24px auto;padding:0 16px;
background:#111;color:#e8e6e1}}
h1,h2{{font-weight:600}} a{{color:#8ec8ff}}
table{{border-collapse:collapse;width:100%;font-size:14px}}
th,td{{border:1px solid #444;padding:6px 8px;text-align:left}}
th{{background:#1c1c1c}}
.note{{color:#e8b86d}}
.bad{{color:#f07178}}
img{{max-width:100%;background:#fff;border:1px solid #333}}
.kpi{{display:flex;flex-wrap:wrap;gap:12px;margin:12px 0}}
.kpi div{{background:#1a1a1a;border:1px solid #333;padding:10px 14px;min-width:140px}}
</style></head><body>
<h1>AlphaHive 日看板</h1>
<p>生成 {now:%Y-%m-%d %H:%M} 北京时间 · 静态页，无需服务 ·
s001 法庭只看 <b>wash_cvd</b></p>
{banner_html}
<div class="kpi">
<div>前向事件<br><b>{counts['n']}</b>（wash {counts['wash']} / bear {counts['bear']}）</div>
<div>wash 24h 均<br><b>{html.escape(str(counts['ret24_wash']))}</b></div>
<div>A 混合<br><b>{_last_equity('paper_equity_A.csv')}</b></div>
<div>B 风控<br><b>{_last_equity('paper_equity_B.csv')}</b></div>
<div>C 确认<br><b>{_last_equity('paper_equity_C.csv')}</b></div>
<div>A·wash<br><b>{_last_equity('paper_equity_A_wash.csv')}</b></div>
<div>C_path72 新<br><b>{_last_equity('paper_equity_C_path72.csv')}</b></div>
<div>D 前向 新<br><b>{fwd_n} 笔 ${fwd_pnl:+.0f}</b></div>
<div>199 意外过期<br><b>{_health_bad()}</b></div>
</div>
<p class="note">D 回填 {dev_n} 笔净值 {_last_equity('paper_equity_D.csv')} — 灰虚线，非前向。</p>
<h2>净值 / BTC / 宏观</h2>
<p><img src="dashboard.png" alt="dashboard"></p>
<h2>回撤</h2>
<p><img src="drawdown.png" alt="drawdown"></p>
<h2>前向事件（最近）</h2>
<table><thead><tr><th>trigger</th><th>symbol</th><th>UTC</th><th>ret_24h%</th></tr></thead>
<tbody>{''.join(rows) or '<tr><td colspan=4>无</td></tr>'}</tbody></table>
<p><a href="../data_health.md">data_health.md</a> ·
<a href="../paper_trade_report.md">paper_trade_report.md</a> ·
<a href="../forward_replay_report.md">forward_replay_report.md</a></p>
</body></html>
"""
    out = OUT_DIR / "index.html"
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    eq = load_equity()
    btc, mayer = load_btc()
    macro = load_macro()
    counts = _fwd_counts()

    fig, axes = plt.subplots(3, 1, figsize=(12, 11), dpi=110)

    ax = axes[0]
    xmax = max((len(s) for s in eq.values()), default=2)
    for key, _fn, label, color, ls in EQ_MAIN:
        if key in eq:
            _plot_equity(ax, eq[key], label, color, ls, xmax)
    ax.set_title("纸面净值：A/B/C + A·wash + C_path72（红）+ D前向（紫）")
    ax.set_ylabel("equity")
    ax.legend(fontsize=8, ncol=2)
    ax.grid(alpha=0.3)

    ax = axes[1]
    ax2 = ax.twinx()
    ax.plot(btc.index[-365:], btc.to_numpy()[-365:], color="#333", linewidth=1, label="BTC")
    ax2.plot(mayer.index[-365:], mayer.to_numpy()[-365:], color="#c44", linewidth=1, label="Mayer")
    ax2.axhline(0.8, color="#4a4", ls="--", lw=0.8)
    ax2.axhline(1.5, color="#a44", ls="--", lw=0.8)
    ax.set_title("BTC + Mayer（binance 活源，近 365 天）")
    ax.legend(loc="upper left")
    ax2.legend(loc="upper right")
    ax.grid(alpha=0.3)

    ax = axes[2]
    ax2m = ax.twinx()
    now = pd.Timestamp.now()
    if "VIX" in macro:
        s90 = macro["VIX"][macro["VIX"].index >= (now - pd.Timedelta(days=90))]
        if len(s90):
            ax.plot(s90.index, s90.to_numpy(), color="#3a7", label="VIX", linewidth=1.2)
    if "SP500" in macro:
        s90 = macro["SP500"][macro["SP500"].index >= (now - pd.Timedelta(days=90))]
        if len(s90):
            ax2m.plot(s90.index, s90.to_numpy(), color="#36c", label="SP500", linewidth=1.2)
    ax.set_ylabel("VIX")
    ax2m.set_ylabel("SP500")
    ax.set_title("宏观近 90 天（本地 VIX 左 / SP500 右）")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2m.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=8)
    ax.grid(alpha=0.3)

    fig.tight_layout()
    png = OUT_DIR / "dashboard.png"
    fig.savefig(png)
    plt.close(fig)

    html_path = write_html(eq, counts)
    print(f"[174] wrote {png}")
    print(f"[174] wrote {html_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
