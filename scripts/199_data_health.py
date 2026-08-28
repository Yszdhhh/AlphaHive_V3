r"""199_data_health.py — 数据源健康监控（U1/U7：跨源一致性监控）。

背景：数据源停更靠人肉发现（coinglass klines 停 07-07、衍生停 06-23 都是事后才知）。
本脚本用 data_registry 统一路径 + 新鲜度检查，输出全部注册源的健康报告：
- 每源：存在性、最后 bar 时间、距今小时、是否过期（阈值 per 源）
- 已知停更源标 KNOWN_STALE（coinglass 衍生维度）区分"预期停更"与"意外过期"
- 新增源只需在 data_registry.health_report() 或本脚本加一行

输出：reports/data_health.md + stdout
用法：python scripts/199_data_health.py
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

TZ_CN = timezone(timedelta(hours=8))  # 展示用北京时间
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from harness.lib.data_registry import health_report, paths  # noqa: E402
from harness.lib.data_cleaning import clean_hourly_klines  # noqa: E402

REPORT = PROJECT_ROOT / "reports" / "data_health.md"

# 预期停更（数据源官方断供，非故障）：停更 → 不告警
KNOWN_STALE = {
    "coinglass_klines": "coinglass 公共接口 klines 停于 2026-07-07（记忆：klines 实际到 07-07）",
    "coinglass_liquidation": "coinglass 清算停于 2026-06-23，E21 前向已切 Coinalyze（196）",
    # history 库按日/增量维护即可；48h 阈值下不因「非实时」误报
    "binance_klines_history": "全历史缓存，非实时链路；新鲜度以 binance_klines(raw) 为准",
}

# 周末无交易（美股/期货）：最后 bar 停在周五 + 今天非周五 → 豁免，不告警
WEEKEND_SOURCES = {"cme_bitcoin", "macro_sp500", "macro_vix"}

# 清洗质量抽样（binance_free klines）
CLEAN_CHECK_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
CLEAN_BAD_RATIO = 0.01  # hard 无效 / 未解 gap 占比上限

# 研究判决产物新鲜度（v2 扩容，2026-08-22）：108 每日据 summary 启停 trigger，陈旧=门控失效
RESEARCH_ARTIFACTS = {
    "event_study_summary.csv": (REPORT.parent / "event_study_summary.csv", 24 * 14,
                                "108 Go/No-Go 门控源；>14 天须重跑 105"),
    "forward_replay_report.md": (REPORT.parent / "forward_replay_report.md", 24 * 1,
                                 "109 前向积累日产物"),
    "paper_trade_report.md": (REPORT.parent / "paper_trade_report.md", 24 * 1,
                              "143 纸面结算日产物"),
    # 宏观断供看护（v2.1，2026-08-22）：Macro_Refresh 退出码全绿但 DXY/VIX_SYNTH 曾断供 57 天的现行案例
    "macro_VIX_SYNTH.parquet": (Path(str(paths.coinglass.macro)) / "VIX_SYNTH.parquet", 24 * 3,
                                "E24b 主槽输入（235 日更）"),
    "macro_DXY.parquet": (Path(str(paths.coinglass.macro)) / "DXY.parquet", 24 * 3,
                          "E27 美元轴（235 日更）"),
    "macro_SP500.parquet": (Path(str(paths.coinglass.macro)) / "SP500.parquet", 24 * 3,
                            "regime 引擎输入（118 日更）"),
}

# 纸面账户净值告警：跌破初始权益 -20% 推警告（纯观察，不改 143）
PAPER_EQUITY_FILES = {
    "A": REPORT.parent / "paper_equity_A.csv",
    "B": REPORT.parent / "paper_equity_B.csv",
    "C": REPORT.parent / "paper_equity_C.csv",
    "C_path72": REPORT.parent / "paper_equity_C_path72.csv",
    "D_forward": REPORT.parent / "paper_equity_D_forward.csv",
}
PAPER_ALERT_DD = -0.20
PAPER_INIT_EQUITY = 10000.0


def _weekend_exempt(name: str, last_str: str, now: datetime) -> bool:
    if name not in WEEKEND_SOURCES or not last_str:
        return False
    last = pd.to_datetime(last_str, errors="coerce")
    if pd.isna(last):
        return False
    # 最后 bar 为 UTC 周五，且当前非周五（周六/周日/周一晨）→ 周末无数据属预期
    return last.weekday() == 4 and now.weekday() != 4


def _hardlink_check() -> tuple[str, int]:
    """history/klines 与 raw_1h/klines 是否仍是同一 inode（拉取 to_parquet 可能拆开）。"""
    hist = Path(str(paths.binance_free.raw_1h)).parent / "history" / "klines"
    raw = Path(str(paths.binance_free.raw_1h)) / "klines"
    if not raw.exists():
        return "- raw klines 目录缺失", 1
    n_same = n_split = n_miss = 0
    split_names: list[str] = []
    for p in raw.glob("*.parquet"):
        h = hist / p.name
        if not h.exists():
            n_miss += 1
            continue
        try:
            if p.samefile(h):
                n_same += 1
            else:
                n_split += 1
                if len(split_names) < 5:
                    split_names.append(p.stem)
        except OSError:
            n_split += 1
    extra = f"（例 {', '.join(split_names)}）" if split_names else ""
    line = f"- samefile={n_same}  split={n_split}{extra}  hist缺={n_miss}"
    return line, (1 if n_split else 0)


def _clean_check(now: datetime) -> tuple[list[str], int]:
    """binance_free klines 抽样跑统一清洗管线，报告 quality_flag 分布（清洗在每日链的可见性）。"""
    rows, problems = [], 0
    klines_dir = paths.binance_free.raw_1h / "klines"
    for sym in CLEAN_CHECK_SYMBOLS:
        p = klines_dir / f"{sym}.parquet"
        if not p.exists():
            rows.append(f"| {sym} | 缺失 | - | - | - | - | - | ❌ |")
            problems += 1
            continue
        d = clean_hourly_klines(pd.read_parquet(p))
        n = len(d)
        flags = d["quality_flag"]
        hard = int((flags & 8).astype(bool).sum())
        unresolved = int(d["is_unresolved_gap"].sum())
        bad = hard / max(n, 1) > CLEAN_BAD_RATIO or unresolved / max(n, 1) > CLEAN_BAD_RATIO
        if bad:
            problems += 1
        rows.append(
            f"| {sym} | {len(pd.read_parquet(p))}→{n} | {int((flags == 0).sum())} | "
            f"{int((flags & 1).astype(bool).sum())} | {int((flags & 2).astype(bool).sum())} | "
            f"{hard} | {unresolved} | {'✅' if not bad else '⚠️'} |")
    return rows, problems


def _research_artifacts_check(now: datetime) -> tuple[list[str], int]:
    """研究判决产物新鲜度（v2）：门控源/日产物停更从静默变当天报警。"""
    rows, problems = [], 0
    for name, (path, max_age_h, note) in RESEARCH_ARTIFACTS.items():
        if not path.exists():
            rows.append(f"| {name} | ❌ 缺失 | - | - | {note} |")
            problems += 1
            continue
        age_h = (now - datetime.fromtimestamp(path.stat().st_mtime, TZ_CN)).total_seconds() / 3600
        status = "✅" if age_h <= max_age_h else f"⚠️ 陈旧 >{max_age_h}h"
        if age_h > max_age_h:
            problems += 1
        rows.append(f"| {name} | ✓ | {datetime.fromtimestamp(path.stat().st_mtime, TZ_CN):%m-%d %H:%M} "
                    f"| {age_h:.0f} | {status} {note} |")
    return rows, problems


def _disabled_pull_klines_check() -> tuple[list[str], int]:
    """disabled_pull 股票/商品代币：小时 puller 故意不拉，靠 218 周同步。超 8 天告警。"""
    import json
    import time as _t
    uni_path = PROJECT_ROOT / "config" / "universe.json"
    try:
        disabled = json.loads(uni_path.read_text(encoding="utf-8")).get("disabled_pull_symbols") or []
    except Exception:
        return [], 0
    kdir = paths.binance_free.raw_1h / "klines"
    rows, problems = [], 0
    now_s = _t.time()
    for sym in disabled:
        p = kdir / f"{sym}.parquet"
        if not p.exists():
            rows.append(f"| {sym} | ❌ 缺失 | - | - | 周同步 218 应覆盖 |")
            problems += 1
            continue
        try:
            last = pd.to_numeric(pd.read_parquet(p, columns=["open_time"])["open_time"],
                                 errors="coerce").max()
            last_s = float(last) / 1000.0 if last > 1e12 else float(last)
            age_h = (now_s - last_s) / 3600.0
        except Exception:
            rows.append(f"| {sym} | ✓ | - | - | ⚠️ 无法读 last bar |")
            problems += 1
            continue
        bad = age_h > 24 * 8
        if bad:
            problems += 1
        last_str = datetime.fromtimestamp(last_s, timezone.utc).strftime("%m-%d %H:%M UTC")
        rows.append(f"| {sym} | ✓ | {last_str} | {age_h:.0f} | "
                    f"{'⚠️ 超周 SLA' if bad else '✅ 周同步口径'} |")
    return rows, problems


def _paper_equity_check() -> tuple[list[str], int]:
    """纸面账户净值告警（v2，纯观察）：跌破初始 -20% 标 ⚠️。B 账户回测曾无声破产，此为看门铃。"""
    rows, problems = [], 0
    for name, path in PAPER_EQUITY_FILES.items():
        if not path.exists():
            continue
        try:
            eq = pd.to_numeric(pd.read_csv(path)["equity"], errors="coerce").dropna()
        except Exception:
            continue
        if eq.empty:
            continue
        cur, peak = float(eq.iloc[-1]), float(eq.cummax().iloc[-1])
        dd = cur / peak - 1.0 if peak > 0 else 0.0
        bad = cur < PAPER_INIT_EQUITY * (1 + PAPER_ALERT_DD)
        if bad:
            problems += 1
        rows.append(f"| {name} | {cur:,.0f} | {peak:,.0f} | {dd:.1%} | {'⚠️ 跌破告警线' if bad else '✅'} |")
    return rows, problems


def main() -> int:
    rep = health_report()
    now = datetime.now(TZ_CN)
    lines = ["# 数据源健康报告（199）\n",
             f"- 生成：{now:%Y-%m-%d %H:%M 北京时间}",
             f"- 来源：config/data_paths.yaml + harness/lib/data_registry.py\n",
             "| 源 | 存在 | 最后 bar | 距今(h) | 状态 |",
             "|---|---|---|---|---|"]
    problems = 0
    for name, r in rep.items():
        if not r.get("exists"):
            status = "❌ 缺失"
            problems += 1
        elif r.get("stale"):
            note = KNOWN_STALE.get(name, "")
            if _weekend_exempt(name, r.get("last") or "", now):
                status = "✅ 正常（周末无交易）"
            else:
                status = f"⚠️ 过期{'（预期停更：' + note + '）' if note else ''}"
                if not note:
                    problems += 1
        else:
            status = "✅ 正常"
        lines.append(f"| {name} | {'✓' if r.get('exists') else '✗'} | {r.get('last') or '-'} | "
                     f"{r.get('age_h') if r.get('age_h') is not None else '-'} | {status} |")

    lines.append("\n## 清洗质量（binance_free klines 抽样，data_cleaning.clean_hourly_klines）")
    lines.append("| symbol | 行数(清洗前→后) | OK | Gap_FFill | Outlier | Hard_Invalid | 未解gap | 状态 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    clean_rows, clean_problems = _clean_check(now)
    lines.extend(clean_rows)
    problems += clean_problems

    hl_line, hl_problems = _hardlink_check()
    lines.append("\n## history↔raw klines 硬链")
    lines.append(hl_line)
    problems += hl_problems

    art_rows, art_problems = _research_artifacts_check(now)
    lines.append("\n## 研究判决产物新鲜度（v2）")
    lines.append("| 产物 | 存在 | 最后更新 | 距今(h) | 状态 |")
    lines.append("|---|---|---|---|---|")
    lines.extend(art_rows)
    problems += art_problems

    dis_rows, dis_problems = _disabled_pull_klines_check()
    lines.append("\n## disabled_pull klines（小时 puller 排除，218 周同步）")
    lines.append("| symbol | 存在 | 最后 bar | 距今(h) | 状态 |")
    lines.append("|---|---|---|---|---|")
    lines.extend(dis_rows)
    problems += dis_problems

    eq_rows, eq_problems = _paper_equity_check()
    lines.append(f"\n## 纸面账户净值（v2，告警线=初始 -20%）")
    lines.append("| 账户 | 当前净值 | 历史峰值 | 当前回撤 | 状态 |")
    lines.append("|---|---|---|---|---|")
    lines.extend(eq_rows)
    problems += eq_problems

    lines.append(f"\n**意外过期/异常源：{problems} 个**（预期停更与周末豁免不计）")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"wrote {REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
