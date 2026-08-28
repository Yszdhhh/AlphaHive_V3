"""143_paper_trade.py — wash_cvd/cvd_bear 候选双账户虚拟交易模拟（只读，不下单）。

账户 A（统计口径）：事件触发 → 下一根 1h bar open 入场 → 固定持有 24h（时间退出，
  无价格止损）→ 与 109 历史统计口径一致，验证"edge 在真交易里是否还存在"。
账户 B（风控口径）：同入场 + 旧项目 chassis/cluster1 规则（参数从 alpha_hive 抄）：
  止损 -20%（2026-08-08 Owner 签批：原 -10% 在 wash_cvd 上是负优化，180 验证 +1.12% vs
  无止损 +2.42%；-20% 折中 +1.82%、触发率 46%→13%）、trailing 峰值回落 50%、
  MDD -15% 减半 / -25% 停新仓、最大持仓 168h。
成本：taker 22bps + 滑点 5bps = 27bps 单边（cluster1 COST_BPS=22 口径 + chassis 滑点）。
仓位管理 v2（2026-08-22 Owner 签批）：各账户独立断路器 + 恢复阶梯 + 并发敞口帽 30%
（reports/mdd_breaker_redesign_proposal.md）；cvd_bear 仅作对照流不建仓（SKIP_NOT_WASH）。

数据：事件流 = reports/forward_replay_returns.csv（108 候选 + 109 收益积累）；
入场/退出价格 = binance_free_db raw_1h klines（与 108 同源，无 emoji 路径）。
幂等：按 alert_id 去重；只结算事件 ts+24h 已过去的行；重复运行不重复记账。

输出：reports/paper_positions.csv（每事件两账户行）、paper_equity_A/B.csv（日净值）、
paper_trade_report.md（汇总对照）。接入计划任务 08:40（109 之后），feishu 通知走
alphahive_feishu_notify.py（kind=paper）。
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone

TZ_CN = timezone(timedelta(hours=8))  # 展示用北京时间
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from harness.lib.data_registry import paths

REPORTS = PROJECT_ROOT / "reports"
EVENTS_CSV = REPORTS / "forward_replay_returns.csv"
POSITIONS_CSV = REPORTS / "paper_positions.csv"
EQUITY_A = REPORTS / "paper_equity_A.csv"
EQUITY_B = REPORTS / "paper_equity_B.csv"
EQUITY_C = REPORTS / "paper_equity_C.csv"
EQUITY_C_PATH72 = REPORTS / "paper_equity_C_path72.csv"
EQUITY_A_WASH = REPORTS / "paper_equity_A_wash.csv"
EQUITY_D = REPORTS / "paper_equity_D.csv"
POSITIONS_D_CSV = REPORTS / "paper_positions_D.csv"
NL_CANDIDATES = REPORTS / "newlisting_candidates.csv"
NL_RAW = PROJECT_ROOT / "data" / "newlisting_raw"
REPORT_MD = REPORTS / "paper_trade_report.md"
BINANCE_ROOT = Path(str(paths.binance_free.raw_1h))
EQUITY_D_FWD = REPORTS / "paper_equity_D_forward.csv"

# 账户/成本参数（抄 alpha_hive chassis_engine + cluster1_live_sim，不新发明）
ENTRY_NOMINAL = 1000.0      # $/事件
COST_BPS = 27               # taker 22 + slippage 5（单边）
HOLD_H_A = 24               # 账户 A 固定持有
STOP_LOSS_B = -0.20         # 账户 B 止损（Owner 签批 2026-08-08：-10% 负优化→-20%，180/验证：均值 +1.12%→+1.82%、触发 46%→13%）
TRAIL_B = -0.50             # 账户 B trailing（cluster1 TRAILING_STOP，峰值回落 50%）
MAX_HOLD_B = 168            # 账户 B 最大持仓（cluster1 MAX_HOLD_HOURS）
# 账户 C_path72（Owner 2026-08-12 签批接入）：path_eff 低三分位 + 4h 确认 + 持有 72h
# 阈值冻结自实验室 conf4 全样本 q33（reports/path_eff_account_layer_233.md）
PATH_EFF_Q33 = 0.3189
HOLD_H_PATH72 = 72
PATH72_SETTLE_H = 90        # 确认+入场+72h 缓冲，可结算窗
MDD_HALVE = -0.15           # 净值回撤 -15% → 仓位减半（chassis MDD_HALVE）
MDD_CLEAR = -0.25           # 净值回撤 -25% → 停新仓（chassis MDD_CLEAR）
# 仓位管理 v2（Owner 签批 2026-08-22，reports/mdd_breaker_redesign_proposal.md）：
# 各账户独立断路器 + 恢复阶梯 + 并发敞口帽。修复 v1 三缺陷：盯 A 却缩放全部账户 /
# size 只降不升 / 固定名义对并发敞口无上限。
MDD_RECOVER_HALF = -0.20    # 从 0.0 恢复到 0.5 需回撤收窄优于 -20%
MDD_RECOVER_FULL = -0.10    # 从 0.5 恢复到 1.0 需回撤收窄优于 -10%
EXPOSURE_CAP = 0.30         # 单账户未平仓名义合计 ≤ 净值的 30%，超限新事件 SKIP_EXPOSURE
OPEN_H = {"a": HOLD_H_A + 1, "b": MAX_HOLD_B + 1, "c": MAX_HOLD_B + 1,
          "cp": HOLD_H_PATH72 + 5 + 1}  # 最坏持有时长（含入场偏移，保守口径）
INIT_EQUITY = 10000.0
HOUR_MS = 3_600_000
# 三级漏斗纪律：2026-08-09 前生成的事件 = development；>= 该时刻 = 前向区
FWD_CUTOFF_MS = int(pd.Timestamp("2026-08-09", tz="UTC").timestamp() * 1000)
# E26 选前姿态（Owner 2026-08-28 执行草案 reports/e26_posture_preregistration_DRAFT.md）：
# 仅 A/B 的 wash_cvd 新开仓 ×0.5；C/C_path72/D 不动；已持仓按原 size 结算。
ELECTION_START_MS = int(pd.Timestamp("2026-08-25", tz="UTC").timestamp() * 1000)
ELECTION_END_MS = int(pd.Timestamp("2026-11-04", tz="UTC").timestamp() * 1000)
ELECTION_SIZE_MULT = 0.5
ELECTION_ACCOUNTS = ("a", "b")


def equity_mdd(pnl: pd.Series, init: float = INIT_EQUITY) -> float:
    """按时间序累计净盈亏的最大回撤（调用方须先按 timestamp 排序）。"""
    s = pd.to_numeric(pnl, errors="coerce").fillna(0.0)
    eq = pd.concat([pd.Series([init]), init + s.cumsum()], ignore_index=True)
    return float((eq / eq.cummax() - 1).min())


def breaker_size(dd: float, cur: float) -> float:
    """仓位管理 v2 断路器（纯函数）：dd=净值/峰值-1（≤0），cur=当前仓位档。

    降档：dd ≤ -25% → 0.0；≤ -15% → 0.5。
    恢复阶梯：0.0 需优于 -20% 回到 0.5；0.5 需优于 -10% 回到 1.0（防深水下立即满仓）。
    停仓态的恢复判断优先于减档分支（否则 -25%→-19% 区间会错误直接给半仓）。
    """
    if dd <= MDD_CLEAR:
        return 0.0
    if cur <= 0.0 + 1e-9:
        return 0.5 if dd > MDD_RECOVER_HALF else 0.0
    if dd <= MDD_HALVE:
        return 0.5
    if cur < 1.0:
        return 1.0 if dd > MDD_RECOVER_FULL else 0.5
    return 1.0


def in_election_window(ts_ms) -> bool:
    try:
        t = int(ts_ms)
    except (TypeError, ValueError):
        return False
    return ELECTION_START_MS <= t < ELECTION_END_MS


def election_size(ts_ms, trigger: str, acct: str, size: float) -> float:
    """选前窗对 A/B wash 新开仓减半；其它账户/对照流/窗外汇总不变。"""
    if str(trigger or "") != "wash_cvd":
        return size
    if acct not in ELECTION_ACCOUNTS:
        return size
    if not in_election_window(ts_ms):
        return size
    return float(size) * ELECTION_SIZE_MULT


def exposure_allows(open_positions: list, now_ms: int, equity: float,
                    size: float, cap: float = EXPOSURE_CAP) -> bool:
    """并发敞口帽（纯函数）：open_positions=[(start_ms,end_ms,notional)]，
    未平仓名义合计 + 新增名义 ≤ cap×equity 才允许开新仓。"""
    live = sum(n for (s, e, n) in open_positions if e > now_ms)
    return live + ENTRY_NOMINAL * size <= cap * max(equity, 1.0)


ACCT_KEYS = ("a", "b", "c", "cp")


def _row_size(old, key: str) -> float:
    """行内账户仓位档：优先 v2 列（account_x_size），缺失/NaN 回退 v1 共享 size 列，再回退 1.0。"""
    v = pd.to_numeric(old.get(key), errors="coerce")
    if pd.isna(v):
        v = pd.to_numeric(old.get("size"), errors="coerce")
    return 1.0 if pd.isna(v) else float(v)


def init_acct_states(pos: pd.DataFrame) -> dict:
    """从历史 positions 重建各账户 {equity, peak, size, open}（v2 起点接续真实账本）。

    - equity/peak：该账户全部 SETTLED 实盈亏的累计路径（SKIP 行 pnl=0 无影响）
    - size：按当前回撤用阶梯定档
    - open：PENDING 行按最坏持有时长计入未平仓名义
    """
    st = {k: {"equity": INIT_EQUITY, "peak": INIT_EQUITY, "size": 1.0, "open": []}
          for k in ACCT_KEYS}
    if pos.empty:
        return st
    pnl_cols = {"a": "account_a_pnl", "b": "account_b_pnl", "c": "account_c_pnl",
                "cp": "account_c_path72_pnl"}
    st_cols = {"a": "account_a_status", "b": "account_b_status", "c": "account_c_status",
               "cp": "account_c_path72_status"}
    reason_skip = {"SKIP_NOT_WASH", "SKIP_EXPOSURE", "NO_ENTRY", "NO_DATA", "PENDING"}
    for k in ACCT_KEYS:
        sub = pos[pos[st_cols[k]].astype(str) == "SETTLED"].sort_values("timestamp_ms")
        pnl = pd.to_numeric(sub[pnl_cols[k]], errors="coerce").fillna(0.0)
        if "account_a_reason" in sub.columns and k in ("a", "b", "c"):
            rcol = f"account_{k}_reason" if k != "cp" else "account_c_path72_reason"
            if rcol in sub.columns:
                mask = ~sub[rcol].astype(str).isin(reason_skip)
                pnl = pnl[mask.reindex(sub.index, fill_value=True)]
        eq = INIT_EQUITY + pnl.cumsum()
        peak = float(pd.concat([pd.Series([INIT_EQUITY]), eq]).cummax().iloc[-1])
        cur_eq = float(eq.iloc[-1]) if len(eq) else INIT_EQUITY
        dd = cur_eq / peak - 1.0 if peak > 0 else 0.0
        st[k]["equity"], st[k]["peak"] = cur_eq, peak
        st[k]["size"] = breaker_size(dd, 1.0)
        pend = pos[pos[st_cols[k]].astype(str) == "PENDING"]
        now_ms = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
        for _, r in pend.iterrows():
            ts = pd.to_numeric(r["timestamp_ms"], errors="coerce")
            sz_col = {"a": "account_a_size", "b": "account_b_size", "c": "account_c_size",
                      "cp": "account_c_path72_size"}.get(k, "size")
            sz = pd.to_numeric(r.get(sz_col), errors="coerce") if sz_col in pos.columns else np.nan
            if pd.isna(sz):
                sz = pd.to_numeric(r.get("size"), errors="coerce")
            sz = 1.0 if pd.isna(sz) else float(sz)
            end = int(ts) + OPEN_H[k] * HOUR_MS if pd.notna(ts) else now_ms
            if end > now_ms:
                st[k]["open"].append((int(ts) if pd.notna(ts) else now_ms, end, ENTRY_NOMINAL * sz))
    return st


def load_events() -> pd.DataFrame:
    df = pd.read_csv(EVENTS_CSV)
    df["timestamp_ms"] = pd.to_numeric(df["timestamp_ms"], errors="coerce").astype("Int64")
    return df


def load_price_paths(symbols: set[str]) -> dict[str, pd.DataFrame]:
    """klines 子集：open/close 按 open_time 索引（时间升序，去重）。"""
    out: dict[str, pd.DataFrame] = {}
    for s in symbols:
        p = BINANCE_ROOT / "klines" / f"{s}.parquet"
        if not p.exists():
            continue
        kl = pd.read_parquet(p)
        if "open_time" not in kl.columns or "open" not in kl.columns or "close" not in kl.columns:
            continue
        kl = kl[["open_time", "open", "close"]].dropna()
        kl = kl.drop_duplicates(subset=["open_time"], keep="last").sort_values("open_time")
        kl["open_time"] = pd.to_numeric(kl["open_time"], errors="coerce").astype(np.int64)
        out[s] = kl
    return out


def _latest_close(sym: str) -> float:
    """最新收盘价：新币主源 newlisting_raw，binance_free 兜底。"""
    for root in (NL_RAW, BINANCE_ROOT / "klines"):
        p = root / f"{sym}.parquet"
        if p.exists():
            try:
                kl = pd.read_parquet(p)
                c = pd.to_numeric(kl["close"], errors="coerce").dropna()
                if len(c):
                    return float(c.iloc[-1])
            except Exception:
                pass
    return np.nan


def path_eff_pre_event(prices: pd.DataFrame, ts: int, lookback: int = 24) -> float:
    """事件前 lookback 根 1h 路径效率 = |净涨跌| / Σ|bar涨跌|（T0 已知，无前视）。"""
    idx = prices["open_time"].to_numpy(dtype=np.int64)
    pos = int(np.searchsorted(idx, ts, side="right") - 1)
    if pos < lookback:
        return float("nan")
    closes = prices["close"].to_numpy(dtype=float)
    c = closes[pos - lookback : pos + 1]
    if len(c) < 6 or not np.isfinite(c).all() or c[0] <= 0:
        return float("nan")
    dr = np.diff(c)
    sum_abs = float(np.nansum(np.abs(dr)))
    net = abs(float(c[-1] - c[0]))
    if sum_abs <= 1e-12:
        return float("nan")
    return net / sum_abs


def simulate_confirm(event: pd.Series, prices: pd.DataFrame, size: float) -> dict:
    """账户 C（V_confirm，148 验证口径）：事件后 4h 收盘确认反弹才入场。

    - 确认：close[pos+4]/close[pos] - 1 > 0（pos+4 收盘时可知，无前视）
    - 入场：open[pos+5]（确认后下一根 bar 开盘）
    - 出场：close[pos+168]（持有 163h，与 148 同窗口口径）
    - 无确认 → NO_ENTRY（不入场，pnl=0）
    """
    ts = int(event["timestamp_ms"])
    idx = prices["open_time"].to_numpy(dtype=np.int64)
    pos = int(np.searchsorted(idx, ts, side="right"))
    if pos < 0 or pos + 168 >= len(prices):
        return {"exit_reason": "NO_DATA", "entry": np.nan, "exit": np.nan,
                "pnl_net": np.nan, "hold_h": np.nan, "path_eff": np.nan}
    opens = prices["open"].to_numpy(dtype=float)
    closes = prices["close"].to_numpy(dtype=float)
    pe = path_eff_pre_event(prices, ts)
    r4 = closes[pos + 4] / closes[pos] - 1.0
    if not np.isfinite(r4) or r4 <= 0:
        return {"exit_reason": "NO_ENTRY", "entry": np.nan, "exit": np.nan,
                "pnl_net": 0.0, "hold_h": np.nan, "path_eff": pe}
    entry = float(opens[pos + 5])
    exit_px = float(closes[pos + 168])
    cost = entry * COST_BPS / 10000.0
    gross = exit_px / (entry + cost) - 1.0
    return {"exit_reason": "TIME", "entry": entry, "exit": exit_px,
            "pnl_net": gross * ENTRY_NOMINAL * size, "hold_h": 163.0, "path_eff": pe}


def simulate_confirm_path72(event: pd.Series, prices: pd.DataFrame, size: float) -> dict:
    """账户 C_path72：path_eff≤PATH_EFF_Q33 + 4h 确认入场 + 持有 72h 时间出。

    - 仅 wash_cvd（s001 冻结规格）。cvd_bear 等弱定义 → SKIP_NOT_WASH
    - path_eff 用事件前 24h（T0 可知）；高于阈值 → NO_ENTRY（几何过滤）
    - 确认/入场同 C；出场 = close[entry_i + 72]
    """
    trig = str(event.get("trigger", "") or "")
    if trig and trig != "wash_cvd":
        pe = path_eff_pre_event(prices, int(event["timestamp_ms"])) if prices is not None and len(prices) else float("nan")
        return {"exit_reason": "SKIP_NOT_WASH", "entry": np.nan, "exit": np.nan,
                "pnl_net": 0.0, "hold_h": np.nan, "path_eff": pe}
    ts = int(event["timestamp_ms"])
    idx = prices["open_time"].to_numpy(dtype=np.int64)
    pos = int(np.searchsorted(idx, ts, side="right"))
    pe = path_eff_pre_event(prices, ts)
    if pos < 0 or pos + 5 + HOLD_H_PATH72 >= len(prices):
        return {"exit_reason": "NO_DATA", "entry": np.nan, "exit": np.nan,
                "pnl_net": np.nan, "hold_h": np.nan, "path_eff": pe}
    if not np.isfinite(pe) or pe > PATH_EFF_Q33:
        return {"exit_reason": "NO_ENTRY", "entry": np.nan, "exit": np.nan,
                "pnl_net": 0.0, "hold_h": np.nan, "path_eff": pe}
    opens = prices["open"].to_numpy(dtype=float)
    closes = prices["close"].to_numpy(dtype=float)
    r4 = closes[pos + 4] / closes[pos] - 1.0
    if not np.isfinite(r4) or r4 <= 0:
        return {"exit_reason": "NO_ENTRY", "entry": np.nan, "exit": np.nan,
                "pnl_net": 0.0, "hold_h": np.nan, "path_eff": pe}
    entry_i = pos + 5
    entry = float(opens[entry_i])
    exit_px = float(closes[entry_i + HOLD_H_PATH72])
    cost = entry * COST_BPS / 10000.0
    gross = exit_px / (entry + cost) - 1.0
    return {"exit_reason": "TIME_72", "entry": entry, "exit": exit_px,
            "pnl_net": gross * ENTRY_NOMINAL * size, "hold_h": float(HOLD_H_PATH72),
            "path_eff": pe}


def simulate(event: pd.Series, prices: pd.DataFrame, hold_h: int,
             stop: float | None, trail: float | None, max_hold_h: int,
             size: float) -> dict:
    """单事件模拟。入场=事件 ts 后第一根 bar open；退出按账户规则。"""
    ts = int(event["timestamp_ms"])
    idx = prices["open_time"].to_numpy(dtype=np.int64)
    pos = int(np.searchsorted(idx, ts, side="right"))
    if pos >= len(prices):
        return {"exit_reason": "NO_DATA", "entry": np.nan, "exit": np.nan,
                "pnl_net": np.nan, "hold_h": np.nan}
    entry = float(prices["open"].iloc[pos])
    closes = prices["close"].to_numpy(dtype=float)
    cost = entry * COST_BPS / 10000.0
    net_entry = entry + cost  # 市价单吃 taker，入场即含成本

    exit_idx: int | None = None
    reason = "TIME"
    if stop is None:
        exit_idx = min(pos + hold_h, len(prices) - 1)
    else:
        peak = entry
        for i in range(pos + 1, min(pos + max_hold_h + 1, len(prices))):
            c = float(closes[i])
            peak = max(peak, c)
            if c <= entry * (1 + stop):
                exit_idx, reason = i, "STOP"
                break
            if trail is not None and c <= peak * (1 + trail):
                exit_idx, reason = i, "TRAIL"
                break
        if exit_idx is None:
            exit_idx = min(pos + max_hold_h, len(prices) - 1)
            reason = "MAX_HOLD"
    exit_px = float(closes[exit_idx])
    gross = exit_px / net_entry - 1.0
    pnl = gross * ENTRY_NOMINAL * size - cost * size  # 出场含 taker（近似，出场不再计滑点）
    return {"exit_reason": reason, "entry": entry, "exit": exit_px,
            "pnl_net": pnl, "hold_h": (exit_idx - pos) * 1.0}


def _d_open_mark(*, fwd_only: bool) -> tuple[int, int, int, float]:
    """D 未到 168h 的候选：笔数、浮盈数、浮亏数、均浮盈%。"""
    if not NL_CANDIDATES.exists():
        return 0, 0, 0, float("nan")
    try:
        cand = pd.read_csv(NL_CANDIDATES)
    except Exception:  # noqa: BLE001
        return 0, 0, 0, float("nan")
    if cand.empty:
        return 0, 0, 0, float("nan")
    now_ms = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    ts = pd.to_numeric(cand["timestamp_ms"], errors="coerce")
    open_ = cand[ts + 168 * HOUR_MS > now_ms].copy()
    if fwd_only:
        open_ = open_[pd.to_numeric(open_["timestamp_ms"], errors="coerce") >= FWD_CUTOFF_MS]
    pcts: list[float] = []
    for _, r in open_.iterrows():
        entry = pd.to_numeric(r.get("entry_px"), errors="coerce")
        px = _latest_close(str(r["symbol"]))
        if pd.isna(entry) or not np.isfinite(px) or float(entry) <= 0:
            continue
        pcts.append((float(px) / float(entry) - 1.0) * 100)
    if not pcts:
        return 0, 0, 0, float("nan")
    arr = np.asarray(pcts, dtype=float)
    return int(len(arr)), int((arr > 0).sum()), int((arr < 0).sum()), float(arr.mean())


def _equity_series(pnl: pd.Series) -> pd.Series:
    """至少两行（初始+当前），空账本也画得出 C_path72 / D 前向。"""
    s = pd.to_numeric(pnl, errors="coerce").fillna(0.0)
    eq = pd.concat([pd.Series([INIT_EQUITY]), INIT_EQUITY + s.cumsum()], ignore_index=True)
    if len(eq) < 2:
        eq = pd.Series([INIT_EQUITY, INIT_EQUITY])
    return eq


def _settled(pos: pd.DataFrame, st_col: str) -> pd.DataFrame:
    """只认显式 SETTLED；空/NaN 不是已结算（修 fillna 虚增 n）。"""
    if pos.empty or st_col not in pos.columns:
        return pos.iloc[0:0].copy()
    return pos[pos[st_col].astype(str) == "SETTLED"].copy()


def _attach_trigger(pos: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    out = pos.copy()
    if "alert_id" not in out.columns:
        return out
    if "trigger" not in events.columns:
        if "trigger" not in out.columns:
            out["trigger"] = ""
        return out
    uniq = events.drop_duplicates("alert_id")
    mp = uniq.set_index(uniq["alert_id"].astype(str))["trigger"].astype(str)
    if "trigger" not in out.columns or out["trigger"].isna().all():
        out["trigger"] = out["alert_id"].astype(str).map(mp)
    else:
        miss = out["trigger"].isna() | (out["trigger"].astype(str) == "")
        out.loc[miss, "trigger"] = out.loc[miss, "alert_id"].astype(str).map(mp)
    return out


def _acct_lines(pos: pd.DataFrame, title: str, pnl_col: str, st_col: str,
                reason_col: str | None, *, fill_note: str = "",
                hide_if_empty: bool = False) -> list[str]:
    sub = _settled(pos, st_col).sort_values("timestamp_ms") if "timestamp_ms" in pos.columns else _settled(pos, st_col)
    if reason_col and reason_col in sub.columns:
        sub = sub[~sub[reason_col].astype(str).isin(["SKIP_NOT_WASH", "SKIP_EXPOSURE"])]
    if pnl_col not in sub.columns:
        return []
    pnl = pd.to_numeric(sub[pnl_col], errors="coerce")
    n = int(pnl.notna().sum())
    if n == 0:
        if hide_if_empty:
            return []
        return [f"## {title}\n",
                f"- 已结算：0 笔；净盈亏 $+0.00；期末净值 ${INIT_EQUITY:.2f}\n"]
    traded = sub
    skip = {"NO_ENTRY", "NO_DATA", "PENDING", "SKIP_NOT_WASH"}
    if reason_col and reason_col in sub.columns:
        traded = sub[~sub[reason_col].astype(str).isin(skip)]
    mdd = equity_mdd(pnl.fillna(0.0)) if n else 0.0
    eq_end = INIT_EQUITY + float(pnl.fillna(0.0).sum())
    lines = [f"## {title}\n",
             f"- 已结算：{n} 笔；净盈亏 ${float(pnl.fillna(0.0).sum()):+.2f}；期末净值 ${eq_end:.2f}"]
    if fill_note:
        lines.append(fill_note)
    if reason_col and "path72" in title.lower().replace(" ", "") or "C_path72" in title:
        tp = pd.to_numeric(traded[pnl_col], errors="coerce") if len(traded) else pd.Series(dtype=float)
        wr = 100 * float((tp > 0).mean()) if len(traded) and tp.notna().any() else 0.0
        lines.append(f"- 其中有成交（过 path_eff+确认）：{len(traded)} 笔；成交胜率 {wr:.1f}%")
        lines.append(f"- path_eff 阈值 ≤{PATH_EFF_Q33}（冻结 q33）；持有 {HOLD_H_PATH72}h；非 wash → SKIP_NOT_WASH")
    wr_all = 100 * float((pnl > 0).mean()) if n else 0.0
    lines.append(f"- 胜率 {wr_all:.1f}%；最大回撤 {mdd:.1%}")
    if reason_col and reason_col in sub.columns and len(sub):
        lines.append(f"- 退出分布：{sub[reason_col].astype(str).value_counts().to_dict()}")
    lines.append("")
    return lines


def settle_newlisting() -> tuple[pd.DataFrame, float]:
    """账户 D（s009）：读 159 候选，结算 ts+168h 已过去的事件。

    入场价 = 候选 entry_px（确认后下一 bar open）；出场 = close[pos+168]。
    幂等：按 alert_id 去重。返回 (positions_df, 累计 pnl)。
    """
    if not NL_CANDIDATES.exists():
        return pd.DataFrame(), 0.0
    cand = pd.read_csv(NL_CANDIDATES)
    if cand.empty:
        return pd.DataFrame(), 0.0
    existing: dict[str, dict] = {}
    if POSITIONS_D_CSV.exists():
        try:
            existing = {r["alert_id"]: r for _, r in pd.read_csv(POSITIONS_D_CSV).iterrows()}
        except Exception:
            existing = {}
    now_ms = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    rows = []
    for _, ev in cand.iterrows():
        aid = str(ev["alert_id"])
        if aid in existing:
            rows.append(existing[aid].to_dict())
            continue
        t = int(ev["timestamp_ms"])
        if t + 168 * HOUR_MS > now_ms:
            continue  # 未到结算窗口
        sym = str(ev["symbol"])
        entry = float(ev["entry_px"])
        closes: np.ndarray | None = None
        axis: np.ndarray | None = None
        p = NL_RAW / f"{sym}.parquet"
        if p.exists():
            try:
                kl = pd.read_parquet(p)
                closes = pd.to_numeric(kl["close"], errors="coerce").to_numpy(dtype=float)
                axis = pd.to_numeric(kl["open_time"], errors="coerce").to_numpy(dtype=np.int64)
            except Exception:
                pass
        if closes is None:
            p2 = BINANCE_ROOT / "klines" / f"{sym}.parquet"
            if p2.exists():
                try:
                    kl = pd.read_parquet(p2)
                    closes = pd.to_numeric(kl["close"], errors="coerce").to_numpy(dtype=float)
                    axis = pd.to_numeric(kl["open_time"], errors="coerce").to_numpy(dtype=np.int64)
                except Exception:
                    pass
        if closes is None or axis is None:
            continue
        pos = int(np.searchsorted(axis, t, side="right")) - 1
        if pos < 0 or pos + 168 >= len(closes) or not np.isfinite(closes[pos + 168]):
            continue
        exit_px = float(closes[pos + 168])
        cost = entry * COST_BPS / 10000.0
        gross = exit_px / (entry + cost) - 1.0
        rows.append({
            "alert_id": aid, "symbol": sym, "timestamp_ms": t,
            "age_days": round(float(ev.get("age_days", np.nan)), 2),
            "mayer": ev.get("mayer", np.nan),
            "entry": entry, "exit": exit_px, "reason": "TIME",
            "pnl_net": gross * ENTRY_NOMINAL, "hold_h": 163.0,
        })
    df = pd.DataFrame(rows) if rows else pd.DataFrame()
    if len(df):
        df.to_csv(POSITIONS_D_CSV, index=False, encoding="utf-8")
    return df, float(df["pnl_net"].sum()) if len(df) else 0.0


def run() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--equity-a", default=str(EQUITY_A))
    ap.add_argument("--equity-b", default=str(EQUITY_B))
    args = ap.parse_args()

    events = load_events()
    if events.empty:
        print("[143] 无事件，跳过")
        return 0
    # 只结算事件 ts+24h 已过去的行（幂等：旧行结果保留在 positions CSV）
    # 账户 B 需 ts+168h 过去才结算（数据不足时标 PENDING，不误判 MAX_HOLD）
    now_ms = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    settle = events[events["timestamp_ms"] + 24 * HOUR_MS <= now_ms].copy()
    settle_a = settle[settle["timestamp_ms"] + 24 * HOUR_MS <= now_ms]
    settle_b = settle[settle["timestamp_ms"] + MAX_HOLD_B * HOUR_MS <= now_ms]
    settle_path72 = settle[settle["timestamp_ms"] + PATH72_SETTLE_H * HOUR_MS <= now_ms]
    print(f"[143] 事件 {len(events)}，A 可结算 {len(settle_a)}，B/C 可结算 {len(settle_b)}，C_path72 可结算 {len(settle_path72)}")
    if settle.empty:
        print("[143] 无可结算事件，跳过")
        return 0

    prices = load_price_paths(set(settle["symbol"]))
    existing = {}
    if POSITIONS_CSV.exists():
        try:
            old = pd.read_csv(POSITIONS_CSV)
            existing = {r["alert_id"]: r for _, r in old.iterrows()}
        except Exception:
            existing = {}

    rows = []
    existing_dirty = False
    # 仓位管理 v2（Owner 签批 2026-08-22）：各账户独立断路器 + 恢复阶梯 + 并发敞口帽。
    # 起点接续真实账本：从存量 positions 重建各账户净值/峰值/仓位档与未平仓名义。
    book = init_acct_states(pd.DataFrame(list(existing.values())) if existing else pd.DataFrame())
    print("[143] v2 断路器起点档位："
          + " ".join(f"{k}={book[k]['size']:.2f}(dd={book[k]['equity'] / max(book[k]['peak'], 1) - 1:+.1%})"
                     for k in ACCT_KEYS))
    settle_a_ids = set(settle_a["alert_id"].astype(str))
    settle_b_ids = set(settle_b["alert_id"].astype(str))
    settle_path_ids = set(settle_path72["alert_id"].astype(str))
    for _, ev in settle.sort_values("timestamp_ms").iterrows():
        aid = str(ev["alert_id"])
        if aid in existing:
            # 已有行：B/C/C_path72 从 PENDING 解锁时必须写回 CSV
            old = existing[aid]
            trig = str(ev.get("trigger", "") or "")
            if trig and old.get("trigger") != trig:
                old["trigger"] = trig
                existing_dirty = True
            # 已结算的非 wash C_path72 从规格外成交改记 SKIP（不计入 s001 法庭）
            if trig and trig != "wash_cvd":
                old_r = str(old.get("account_c_path72_reason", "") or "")
                if old_r not in ("SKIP_NOT_WASH",) and str(old.get("account_c_path72_status", "")) == "SETTLED":
                    old["account_c_path72_reason"] = "SKIP_NOT_WASH"
                    old["account_c_path72_pnl"] = 0.0
                    old["account_c_path72_entry"] = np.nan
                    old["account_c_path72_exit"] = np.nan
                    old["account_c_path72_hold_h"] = np.nan
                    existing_dirty = True
            px = prices.get(ev["symbol"])
            if px is not None and len(px):
                if aid in settle_b_ids:
                    if old.get("account_b_status") == "PENDING":
                        b = simulate(ev, px, MAX_HOLD_B, STOP_LOSS_B, TRAIL_B, MAX_HOLD_B,
                                     _row_size(old, "account_b_size"))
                        old["account_b_status"] = "SETTLED"
                        old["account_b_entry"] = b["entry"]
                        old["account_b_exit"] = b["exit"]
                        old["account_b_reason"] = b["exit_reason"]
                        old["account_b_pnl"] = b["pnl_net"]
                        old["account_b_hold_h"] = b["hold_h"]
                        existing_dirty = True
                        sb = book["b"]
                        pnl_b = float(b["pnl_net"])
                        sb["equity"] += pnl_b if np.isfinite(pnl_b) else 0.0
                        sb["peak"] = max(sb["peak"], sb["equity"])
                        sb["size"] = breaker_size(sb["equity"] / max(sb["peak"], 1) - 1.0, sb["size"])
                    if old.get("account_c_status") == "PENDING":
                        c = simulate_confirm(ev, px, _row_size(old, "account_c_size"))
                        old["account_c_status"] = "SETTLED"
                        old["account_c_entry"] = c["entry"]
                        old["account_c_exit"] = c["exit"]
                        old["account_c_reason"] = c["exit_reason"]
                        old["account_c_pnl"] = c["pnl_net"]
                        old["account_c_hold_h"] = c["hold_h"]
                        old["path_eff"] = c.get("path_eff", np.nan)
                        existing_dirty = True
                        sc = book["c"]
                        pnl_c = float(c["pnl_net"])
                        sc["equity"] += pnl_c if np.isfinite(pnl_c) else 0.0
                        sc["peak"] = max(sc["peak"], sc["equity"])
                        sc["size"] = breaker_size(sc["equity"] / max(sc["peak"], 1) - 1.0, sc["size"])
                if aid in settle_path_ids or (trig and trig != "wash_cvd"):
                    st_p = old.get("account_c_path72_status", "PENDING")
                    if st_p is None or (isinstance(st_p, float) and np.isnan(st_p)) or str(st_p) == "PENDING":
                        cp = simulate_confirm_path72(ev, px, _row_size(old, "account_c_path72_size"))
                        old["account_c_path72_status"] = "SETTLED"
                        old["account_c_path72_entry"] = cp["entry"]
                        old["account_c_path72_exit"] = cp["exit"]
                        old["account_c_path72_reason"] = cp["exit_reason"]
                        old["account_c_path72_pnl"] = cp["pnl_net"]
                        old["account_c_path72_hold_h"] = cp["hold_h"]
                        old["path_eff"] = cp.get("path_eff", old.get("path_eff", np.nan))
                        existing_dirty = True
                existing[aid] = old
            continue
        trig = str(ev.get("trigger", "") or "")
        if trig and trig != "wash_cvd":
            # Owner 签批 2026-08-22：cvd_bear 仅作对照流，不再进 A/B/C 仓位（与 C_path72 的 SKIP 同款）。
            # 事件仍留在 forward_replay_returns.csv 由 109 积累收益，对照研究不受影响；
            # 此前已结算的历史仓位保留原状，不回溯改账。
            rows.append({
                "alert_id": aid, "symbol": ev["symbol"], "timestamp_ms": int(ev["timestamp_ms"]),
                "trigger": trig,
                "account_a_status": "SETTLED", "account_a_entry": np.nan, "account_a_exit": np.nan,
                "account_a_reason": "SKIP_NOT_WASH", "account_a_pnl": 0.0, "account_a_hold_h": np.nan,
                "account_b_status": "SETTLED", "account_b_entry": np.nan, "account_b_exit": np.nan,
                "account_b_reason": "SKIP_NOT_WASH", "account_b_pnl": 0.0, "account_b_hold_h": np.nan,
                "account_c_status": "SETTLED", "account_c_entry": np.nan, "account_c_exit": np.nan,
                "account_c_reason": "SKIP_NOT_WASH", "account_c_pnl": 0.0, "account_c_hold_h": np.nan,
                "account_c_path72_status": "SETTLED", "account_c_path72_entry": np.nan,
                "account_c_path72_exit": np.nan, "account_c_path72_reason": "SKIP_NOT_WASH",
                "account_c_path72_pnl": 0.0, "account_c_path72_hold_h": np.nan,
                "path_eff": np.nan, "size": 1.0,
                "account_a_size": 1.0, "account_b_size": 1.0,
                "account_c_size": 1.0, "account_c_path72_size": 1.0,
                "election_window": in_election_window(ev.get("timestamp_ms")),
            })
            continue
        px = prices.get(ev["symbol"])
        if px is None or len(px) == 0:
            continue
        ev_ts = int(ev["timestamp_ms"])
        e26 = in_election_window(ev_ts)
        # v2：每账户独立仓位档 + 并发敞口帽（超帽 → SKIP_EXPOSURE，不建仓不计盈亏）
        # E26：A/B wash 新开仓在选前窗再乘 0.5（断路器档位本身不改，避免选后窗被卡住半档）
        sizes, skipped = {}, {}
        for k in ACCT_KEYS:
            s = book[k]
            s["open"] = [(st_, en_, n_) for (st_, en_, n_) in s["open"] if en_ > ev_ts]
            sz = election_size(ev_ts, trig, k, s["size"])
            ok = exposure_allows(s["open"], ev_ts, s["equity"], sz)
            sizes[k] = sz
            skipped[k] = not ok
        a_status = "SETTLED" if aid in settle_a_ids else "PENDING"
        b_status = "SETTLED" if aid in settle_b_ids else "PENDING"
        c_status = "SETTLED" if aid in settle_b_ids else "PENDING"  # C 与 B 同需 168h
        cp_status = "SETTLED" if aid in settle_path_ids else "PENDING"

        def _ph(reason: str):
            return {"entry": np.nan, "exit": np.nan, "exit_reason": reason,
                    "pnl_net": 0.0, "hold_h": np.nan}

        a = (simulate(ev, px, HOLD_H_A, None, None, HOLD_H_A, sizes["a"])
             if (a_status == "SETTLED" and not skipped["a"]) else
             _ph("SKIP_EXPOSURE" if (a_status == "SETTLED" and skipped["a"]) else "PENDING"))
        b = (simulate(ev, px, MAX_HOLD_B, STOP_LOSS_B, TRAIL_B, MAX_HOLD_B, sizes["b"])
             if (b_status == "SETTLED" and not skipped["b"]) else
             _ph("SKIP_EXPOSURE" if (b_status == "SETTLED" and skipped["b"]) else "PENDING"))
        c = (simulate_confirm(ev, px, sizes["c"])
             if (c_status == "SETTLED" and not skipped["c"]) else
             _ph("SKIP_EXPOSURE" if (c_status == "SETTLED" and skipped["c"]) else "PENDING"))
        cp = (simulate_confirm_path72(ev, px, sizes["cp"])
              if (cp_status == "SETTLED" and not skipped["cp"]) else
              _ph("SKIP_EXPOSURE" if (cp_status == "SETTLED" and skipped["cp"]) else "PENDING"))
        row = {
            "alert_id": aid, "symbol": ev["symbol"], "timestamp_ms": int(ev["timestamp_ms"]),
            "trigger": str(ev.get("trigger", "") or ""),
            "account_a_status": a_status,
            "account_a_entry": a["entry"], "account_a_exit": a["exit"],
            "account_a_reason": a["exit_reason"], "account_a_pnl": a["pnl_net"],
            "account_a_hold_h": a["hold_h"],
            "account_b_status": b_status,
            "account_b_entry": b["entry"], "account_b_exit": b["exit"],
            "account_b_reason": b["exit_reason"], "account_b_pnl": b["pnl_net"],
            "account_b_hold_h": b["hold_h"],
            "account_c_status": c_status,
            "account_c_entry": c["entry"], "account_c_exit": c["exit"],
            "account_c_reason": c["exit_reason"], "account_c_pnl": c["pnl_net"],
            "account_c_hold_h": c["hold_h"],
            "account_c_path72_status": cp_status,
            "account_c_path72_entry": cp["entry"], "account_c_path72_exit": cp["exit"],
            "account_c_path72_reason": cp["exit_reason"], "account_c_path72_pnl": cp["pnl_net"],
            "account_c_path72_hold_h": cp["hold_h"],
            "path_eff": cp.get("path_eff", c.get("path_eff", np.nan)),
            "size": sizes["a"],
            "account_a_size": sizes["a"], "account_b_size": sizes["b"],
            "account_c_size": sizes["c"], "account_c_path72_size": sizes["cp"],
            "election_window": bool(e26),
        }
        rows.append(row)
        # v2 断路器：各账户用自己的已结算 pnl 更新净值/峰值/仓位档；建仓即占敞口
        for k, res, status in (("a", a, a_status), ("b", b, b_status),
                               ("c", c, c_status), ("cp", cp, cp_status)):
            reason_k = str(res.get("exit_reason") or "")
            if reason_k in ("SKIP_EXPOSURE", "NO_ENTRY", "NO_DATA"):
                continue  # 未建仓，不占敞口不更新净值
            s = book[k]
            s["open"].append((ev_ts, ev_ts + OPEN_H[k] * HOUR_MS, ENTRY_NOMINAL * sizes[k]))
            if status != "SETTLED":
                continue
            pnl_k = float(res.get("pnl_net"))
            s["equity"] += pnl_k if np.isfinite(pnl_k) else 0.0
            s["peak"] = max(s["peak"], s["equity"])
            s["size"] = breaker_size(s["equity"] / max(s["peak"], 1) - 1.0, s["size"])

    if rows or existing_dirty:
        parts = [pd.DataFrame(list(existing.values()))]
        if rows:
            parts.append(pd.DataFrame(rows))
        merged = pd.concat(parts, ignore_index=True)
        # 升级路径可能与新建路径重复同一 alert_id → 保留最后（新建/已升级）
        if "alert_id" in merged.columns:
            merged = merged.drop_duplicates(subset=["alert_id"], keep="last")
        merged.to_csv(POSITIONS_CSV, index=False, encoding="utf-8")
        print(f"[143] positions {len(merged)} 行 → {POSITIONS_CSV}")

    # 日净值：A/B/C/C_path72 分别用各自 SETTLED pnl 重建
    if POSITIONS_CSV.exists():
        pos = pd.read_csv(POSITIONS_CSV)
        if not pos.empty:
            pos = _attach_trigger(pos, events)
            acct_specs = [
                ("A", "account_a_pnl", "account_a_status", args.equity_a),
                ("B", "account_b_pnl", "account_b_status", args.equity_b),
                ("C", "account_c_pnl", "account_c_status", EQUITY_C),
            ]
            if "account_c_path72_pnl" in pos.columns:
                acct_specs.append(
                    ("C_path72", "account_c_path72_pnl", "account_c_path72_status", EQUITY_C_PATH72)
                )
            for acct, pnl_col, st_col, path in acct_specs:
                if pnl_col not in pos.columns:
                    continue
                sub = pos[pos[st_col].astype(str) == "SETTLED"].sort_values("timestamp_ms")
                if acct == "C_path72" and "trigger" in sub.columns:
                    sub = sub[sub["trigger"].astype(str) == "wash_cvd"]
                pnl = pd.to_numeric(sub[pnl_col], errors="coerce").fillna(0.0)
                eq = _equity_series(pnl)
                eq.to_csv(path, index=False, header=["equity"], encoding="utf-8")
                print(f"[143] equity_{acct} 尾值 {eq.iloc[-1]:.2f} n={len(eq)-1} → {path}")
            # s001 法庭净值：A 且仅 wash_cvd
            if "trigger" in pos.columns and "account_a_pnl" in pos.columns:
                wash = pos[(pos["account_a_status"].astype(str) == "SETTLED")
                           & (pos["trigger"].astype(str) == "wash_cvd")].sort_values("timestamp_ms")
                eq_w = _equity_series(pd.to_numeric(wash["account_a_pnl"], errors="coerce").fillna(0.0)
                                      if len(wash) else pd.Series(dtype=float))
                eq_w.to_csv(EQUITY_A_WASH, index=False, header=["equity"], encoding="utf-8")
                print(f"[143] equity_A_wash 尾值 {eq_w.iloc[-1]:.2f} → {EQUITY_A_WASH}")

    # 账户 D（s009 新币×确认）：159 候选结算 + 净值
    df_d, pnl_d = settle_newlisting()
    if len(df_d):
        eq_d = pd.concat([pd.Series([INIT_EQUITY]),
                          INIT_EQUITY + df_d.sort_values("timestamp_ms")["pnl_net"].cumsum()],
                         ignore_index=True)
        eq_d.to_csv(EQUITY_D, index=False, header=["equity"], encoding="utf-8")
        print(f"[143] 账户 D: {len(df_d)} 笔，净盈亏 ${pnl_d:+.2f} → {POSITIONS_D_CSV}")
        # Mayer 分层统计（166/168 周期增强观察：熊市 Mayer<0.8）
        if "mayer" in df_d.columns:
            m = pd.to_numeric(df_d["mayer"], errors="coerce")
            bear = df_d[m < 0.8]
            other = df_d[m >= 0.8]
            lines2 = [f"- 账户 D 周期分层：熊市(Mayer<0.8) n={len(bear)} "
                      f"盈亏 ${bear['pnl_net'].sum():+.2f}（均值 ${bear['pnl_net'].mean():+.2f}/笔） | "
                      f"非熊市 n={len(other)} 盈亏 ${other['pnl_net'].sum():+.2f}（均值 ${other['pnl_net'].mean():+.2f}/笔）"]
            # 追加到报告文件
            report_txt = REPORT_MD.read_text(encoding="utf-8") if REPORT_MD.exists() else ""
            if "周期分层" not in report_txt:
                REPORT_MD.write_text(report_txt + "\n" + "\n".join(lines2) + "\n", encoding="utf-8")
    else:
        print("[143] 账户 D: 无结算")

    # 汇总报告
    pos = pd.read_csv(POSITIONS_CSV) if POSITIONS_CSV.exists() else pd.DataFrame()
    if not pos.empty:
        pos = _attach_trigger(pos, events)
    lines = ["# 虚拟交易报告\n",
             f"- 生成：{datetime.now(TZ_CN):%Y-%m-%d %H:%M 北京时间}",
             f"- 事件源：{EVENTS_CSV.name}；入场=事件后下一 bar open；成本={COST_BPS}bps 单边",
             f"- A=固定持有 {HOLD_H_A}h 时间退出；B=止损 {STOP_LOSS_B:.0%}/trailing {TRAIL_B:.0%}/上限 {MAX_HOLD_B}h",
             f"- MDD 断路器 v2（2026-08-22 Owner 签批）：各账户独立断路器（-15% 减半/-25% 停新仓，"
             f"恢复阶梯 优于-20%→半档、优于-10%→满档）+ 单账户并发敞口帽 {EXPOSURE_CAP:.0%}；"
             + "当前档位 " + " ".join(f"{k.upper()}={book[k]['size']:.2f}" for k in ACCT_KEYS)
             + f"；仓位 ${ENTRY_NOMINAL:.0f}/事件；初始 ${INIT_EQUITY:.0f}\n",
             "## 账户口径",
             "| 账户 | 事件源 | 入场 | 退出 |",
             "|---|---|---|---|",
             "| A | 分账：wash_cvd = s001 法庭；cvd_bear = 弱定义对照 | 下一 bar open | 24h |",
             "| B | 同 A | 同 A | 止损 -20% / trailing 50% / 上限 168h |",
             "| C | 同 A | 4h 确认后入场 | 163h |",
             f"| C_path72 | **仅 wash_cvd** | path_eff≤{PATH_EFF_Q33} + 4h 确认 | {HOLD_H_PATH72}h |",
             "| D · 回填 | s009 历史回填 | 确认后下一 bar | 163h；**非前向** |",
             "| D · 前向 | s009 自 8-09 | 同上 | 163h |",
             "",
             "> **数据性质**：A/B/C = 108 实时扫描（8-06 起）。"
             "s001 判决只看 **wash_cvd** 子集。D 回填 ≠ 前向影子。",
             "> **2026-08-22 起（Owner 签批）：cvd_bear 仅作对照流，不再进 A/B/C 仓位**"
             "（新事件记 SKIP_NOT_WASH 不建仓；此前已结算仓位保留原状）。",
             "> **E26 选前窗（2026-08-25 → 2026-11-03 UTC，Owner 2026-08-28 执行）："
             "仅 A/B 的 wash_cvd 新开仓 size×0.5；C/C_path72/D 与已持仓不动。**",
             ""]
    if pos.empty:
        lines.append("尚无结算仓位。")
    else:
        specs = [
            ("A", "account_a_pnl", "account_a_status", "account_a_reason"),
            ("B", "account_b_pnl", "account_b_status", "account_b_reason"),
            ("C", "account_c_pnl", "account_c_status", "account_c_reason"),
        ]
        for acct, pnl_col, st_col, reason_col in specs:
            if pnl_col not in pos.columns:
                continue
            lines.extend(_acct_lines(pos, f"账户 {acct}（混合 trigger，日记）",
                                     pnl_col, st_col, reason_col, hide_if_empty=False))
            if "trigger" in pos.columns:
                wash = pos[pos["trigger"].astype(str) == "wash_cvd"]
                bear = pos[pos["trigger"].astype(str) == "cvd_bear_divergence"]
                lines.extend(_acct_lines(wash, f"账户 {acct} · wash_cvd（s001 法庭）",
                                         pnl_col, st_col, reason_col, hide_if_empty=(acct != "A")))
                lines.extend(_acct_lines(bear, f"账户 {acct} · cvd_bear（弱定义对照）",
                                         pnl_col, st_col, reason_col, hide_if_empty=True))
        if "account_c_path72_pnl" in pos.columns:
            wash = pos[pos["trigger"].astype(str) == "wash_cvd"] if "trigger" in pos.columns else pos
            lines.extend(_acct_lines(
                wash, "账户 C_path72 · wash_cvd（新账户）",
                "account_c_path72_pnl", "account_c_path72_status", "account_c_path72_reason",
                hide_if_empty=False))
    # D：回填 / 前向拆开
    if POSITIONS_D_CSV.exists():
        df_d2 = pd.read_csv(POSITIONS_D_CSV)
        if len(df_d2):
            df_d2 = df_d2.sort_values("timestamp_ms")
            ts_d = pd.to_numeric(df_d2["timestamp_ms"], errors="coerce")
            dev = df_d2[ts_d < FWD_CUTOFF_MS]
            fwd = df_d2[ts_d >= FWD_CUTOFF_MS]
            for label, part, eq_path in (
                ("账户 D · 回填（非前向）", dev, None),
                ("账户 D · 前向", fwd, EQUITY_D_FWD),
            ):
                if part.empty:
                    lines.append(f"## {label}\n")
                    is_fwd = "D · 前向" in label
                    if is_fwd:
                        lines.append("- **数据性质：前向影子（ts≥2026-08-09）；已结算 0，看未平仓**")
                    lines.append(f"- 已结算：0 笔；净盈亏 $+0.00；期末净值 ${INIT_EQUITY:.2f}")
                    n_open, n_up, n_dn, mean_pct = _d_open_mark(fwd_only=True)
                    if is_fwd:
                        lines.append(
                            f"- 未平仓：{n_open} 笔；浮盈 {n_up} / 浮亏 {n_dn}"
                            + (f"；均浮 {mean_pct:+.1f}%" if n_open else "")
                        )
                    lines.append("")
                    if eq_path is not None:
                        _equity_series(pd.Series(dtype=float)).to_csv(
                            eq_path, index=False, header=["equity"], encoding="utf-8")
                    continue
                pnl_p = pd.to_numeric(part["pnl_net"], errors="coerce").fillna(0.0)
                mdd_p = equity_mdd(pnl_p)
                eq_p = INIT_EQUITY + float(pnl_p.sum())
                lines.append(f"## {label}\n")
                if "回填" in label:
                    lines.append("- **数据性质：development 回填，不能当前向证据**")
                else:
                    lines.append("- **数据性质：前向影子（ts≥2026-08-09）**")
                lines.append(f"- 已结算：{len(part)} 笔；净盈亏 ${float(pnl_p.sum()):+.2f}；期末净值 ${eq_p:.2f}")
                lines.append(f"- 胜率 {100 * float((pnl_p > 0).mean()):.1f}%；最大回撤 {mdd_p:.1%}")
                if "reason" in part.columns:
                    lines.append(f"- 退出分布：{part['reason'].value_counts().to_dict()}")
                if "D · 前向" in label:
                    n_open, n_up, n_dn, mean_pct = _d_open_mark(fwd_only=True)
                    lines.append(
                        f"- 未平仓：{n_open} 笔；浮盈 {n_up} / 浮亏 {n_dn}"
                        + (f"；均浮 {mean_pct:+.1f}%" if n_open else "")
                    )
                lines.append("")
                if eq_path is not None:
                    eq_s = pd.concat([pd.Series([INIT_EQUITY]), INIT_EQUITY + pnl_p.cumsum()],
                                     ignore_index=True)
                    eq_s.to_csv(eq_path, index=False, header=["equity"], encoding="utf-8")
    # 当前持仓明细：A/B/C PENDING + D 未到 168h 结算窗（含现价浮盈、持仓时长、批次）
    now_ms = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    pend_rows: list[tuple[str, str, float | None, float, float, float, str]] = []
    if POSITIONS_CSV.exists():
        pos_all = pd.read_csv(POSITIONS_CSV)
        ev_by_aid = {str(e["alert_id"]): e for _, e in events.iterrows()}
        for acct, st_col in [("A", "account_a_status"), ("B", "account_b_status"),
                             ("C", "account_c_status"),
                             ("C_path72", "account_c_path72_status")]:
            if st_col not in pos_all.columns:
                continue
            pend = pos_all[pos_all[st_col].fillna("PENDING") == "PENDING"]
            for _, r in pend.iterrows():
                sym = str(r["symbol"])
                px = prices.get(sym)
                now_px = float(px["close"].iloc[-1]) if px is not None and len(px) else np.nan
                # B/C PENDING 未存 entry；同一事件 A/B/C 入场价相同 → 取 account_a_entry
                entry = (pd.to_numeric(r["account_a_entry"], errors="coerce")
                         if pd.isna(pd.to_numeric(r[f"account_{acct.lower()}_entry"], errors="coerce"))
                         else pd.to_numeric(r[f"account_{acct.lower()}_entry"], errors="coerce"))
                if pd.isna(entry) and str(r["alert_id"]) in ev_by_aid:
                    ev = ev_by_aid[str(r["alert_id"])]
                    p2 = prices.get(sym)
                    if p2 is not None and len(p2):
                        entry = float(simulate(ev, p2, HOLD_H_A, None, None, HOLD_H_A, 1.0)["entry"])
                ts = pd.to_numeric(r["timestamp_ms"], errors="coerce")
                if pd.isna(entry) or pd.isna(ts):
                    continue
                hold_h = (now_ms - float(ts)) / HOUR_MS
                pnl_pct = (now_px / float(entry) - 1.0) * 100 if np.isfinite(now_px) else np.nan
                batch = "前向" if float(ts) >= FWD_CUTOFF_MS else "dev"
                pend_rows.append((acct, sym, float(entry), now_px, pnl_pct, hold_h, batch))
    if NL_CANDIDATES.exists():
        try:
            cand_d = pd.read_csv(NL_CANDIDATES)
            ts_d = pd.to_numeric(cand_d["timestamp_ms"], errors="coerce")
            pend_d = cand_d[ts_d + 168 * HOUR_MS > now_ms]
            for _, r in pend_d.iterrows():
                sym = str(r["symbol"])
                entry = pd.to_numeric(r["entry_px"], errors="coerce")
                now_px = _latest_close(sym)
                if pd.isna(entry) or pd.isna(r["timestamp_ms"]):
                    continue
                hold_h = (now_ms - float(r["timestamp_ms"])) / HOUR_MS
                pnl_pct = (now_px / float(entry) - 1.0) * 100 if np.isfinite(now_px) else np.nan
                batch = "前向" if float(r["timestamp_ms"]) >= FWD_CUTOFF_MS else "回填"
                acct_d = "D前向" if batch == "前向" else "D回填"
                pend_rows.append((acct_d, sym, float(entry), now_px, pnl_pct, hold_h, batch))
        except Exception:
            pass
    if pend_rows:
        lines.append("## 当前持仓（未平仓，现价浮盈；批次=前向/回填）\n")
        lines.append("| 账户 | symbol | 入场价 | 现价 | 浮盈% | 持仓时长(h) | 批次 |")
        lines.append("|---|---|---|---|---|---|---|")
        for acct, sym, entry, now_px, pnl_pct, hold_h, batch in sorted(pend_rows, key=lambda x: x[0]):
            pnl_s = f"{pnl_pct:+.1f}" if np.isfinite(pnl_pct) else "-"
            px_s = f"{now_px:.6g}" if np.isfinite(now_px) else "-"
            lines.append(f"| {acct} | {sym} | {entry:.6g} | {px_s} | {pnl_s} | {hold_h:.0f} | {batch} |")
        lines.append("")

    # D 账户单币盈亏聚合（262 笔结算）
    if POSITIONS_D_CSV.exists():
        df_d2 = pd.read_csv(POSITIONS_D_CSV)
        if len(df_d2):
            pnl_col = pd.to_numeric(df_d2["pnl_net"], errors="coerce").fillna(0.0)
            g = df_d2.assign(pnl=pnl_col).groupby("symbol")["pnl"]
            agg = pd.DataFrame({"n": g.size(), "sum": g.sum(),
                                "win": g.apply(lambda s: (s > 0).sum())})
            agg["winrate"] = agg["win"] / agg["n"]
            top = agg.sort_values("sum", ascending=False).head(10)
            worst = agg.sort_values("sum").head(5)
            lines.append("## 账户 D · 回填 单币盈亏（development，非前向）\n")
            lines.append("| symbol | 笔数 | 累计盈亏$ | 胜率 |")
            lines.append("|---|---|---|---|")
            for sym, r in top.iterrows():
                lines.append(f"| {sym} | {int(r['n'])} | {r['sum']:+.2f} | {r['winrate']:.0%} |")
            if len(top) < len(agg):
                lines.append(f"| …其余 {len(agg) - len(top)} 币 | | | |")
            if len(worst):
                lines.append("\n亏损最多："
                             + "；".join(f"{s} {r['sum']:+.0f}$({int(r['n'])}笔)"
                                         for s, r in worst.iterrows()))
            lines.append("")
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[143] wrote {REPORT_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
