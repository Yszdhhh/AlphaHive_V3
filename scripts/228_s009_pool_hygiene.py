r"""228 — s009/D 池子卫生：纯山寨 vs 股票代币（描述性）。

数据：reports/newlisting_candidates.csv + paper_positions_D.csv（若有）
输出：reports/s009_pool_hygiene_228.md
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "s009_pool_hygiene_228.md"

STOCKISH = {
    "NVDAUSDT", "TSLAUSDT", "AAPLUSDT", "AMZNUSDT", "METAUSDT", "MSFTUSDT",
    "COINUSDT", "MSTRUSDT", "AMDUSDT", "INTCUSDT", "CRCLUSDT", "SPCXUSDT",
    "MUUSDT", "SNDKUSDT", "XAUUSDT", "XAGUSDT", "BZUSDT", "PAXGUSDT",
}


def main() -> int:
    with (ROOT / "config" / "universe.json").open(encoding="utf-8") as f:
        STOCKISH.update(json.load(f).get("disabled_pull_symbols", []))

    cand_p = ROOT / "reports" / "newlisting_candidates.csv"
    d_p = ROOT / "reports" / "paper_positions_D.csv"
    lines = [f"# 228 s009 池子卫生\n", f"- date: {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}\n"]

    if cand_p.exists():
        c = pd.read_csv(cand_p)
        c["stockish"] = c["symbol"].isin(STOCKISH)
        lines.append("## newlisting_candidates\n")
        lines.append(f"- n={len(c)} stockish={int(c['stockish'].sum())} pure_alt={int((~c['stockish']).sum())}")
        lines.append(f"- stockish share={c['stockish'].mean()*100:.1f}%")
        if "age_days" in c.columns:
            lines.append(
                f"- age_days med pure={c.loc[~c.stockish,'age_days'].median():.1f} "
                f"stock={c.loc[c.stockish,'age_days'].median():.1f}"
            )
        # top symbols
        lines.append("\n### top symbols\n```")
        lines.append(c["symbol"].value_counts().head(12).to_string())
        lines.append("```\n")

    if d_p.exists():
        d = pd.read_csv(d_p)
        d["stockish"] = d["symbol"].isin(STOCKISH)
        # pnl columns vary
        pnl_col = None
        for col in ("pnl", "account_d_pnl", "realized_pnl", "pnl_usd"):
            if col in d.columns:
                pnl_col = col
                break
        # try compute from entry exit if needed
        if pnl_col is None and "entry" in d.columns and "exit" in d.columns:
            d["pnl_proxy"] = pd.to_numeric(d["exit"], errors="coerce") / pd.to_numeric(d["entry"], errors="coerce") - 1
            pnl_col = "pnl_proxy"
        lines.append("## paper_positions_D\n")
        lines.append(f"- n={len(d)} stockish={int(d['stockish'].sum())} pure={int((~d['stockish']).sum())}")
        if pnl_col:
            for lab, m in [("pure_alt", ~d["stockish"]), ("stockish", d["stockish"])]:
                x = pd.to_numeric(d.loc[m, pnl_col], errors="coerce").dropna()
                if len(x):
                    lines.append(
                        f"- {lab}: n={len(x)} mean={x.mean()*100:.2f}% med={x.median()*100:.2f}% pos={(x>0).mean()*100:.0f}%"
                    )
        # forward vs backfill if column exists
        for col in ("batch", "data_nature", "性质", "source"):
            if col in d.columns:
                lines.append(f"\n### by {col}\n```")
                lines.append(d[col].value_counts().to_string())
                lines.append("```\n")
                break
        lines.append(
            "\n**注意**：D 账户大量历史回填 ≠ 前向验证；本报告仅池子结构卫生。\n"
        )
    else:
        lines.append("- paper_positions_D 缺失\n")

    lines.append("## 结论\n")
    lines.append("- 若 stockish 占比高且 pnl 拖累 → 前向规则应 **排除股票代币** 再判决 s009")
    lines.append("- 不因此单独开新 alpha 线\n")
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
