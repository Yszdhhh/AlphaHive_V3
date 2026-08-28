"""108_contract_monitor.py — 前向合约监控（Phase 4 影子）。

在 coinglass 停更后的 binance_free_db 前向区，对 universe 山寨池检测
contract_anomaly_rules.yaml 中【事件研究判定 GO】的 trigger。只读影子，不下单。

诚实边界（重要）：
- 前向区数据维度 ≠ coinglass：binance_free_db 只有 klines/oi/taker/funding，
  【无】liquidation、ls_top_trader、真 cum_vol_delta。
  → liq_cascade_* 与 top_trader_* 前向不可测（数据源无此维度），直接跳过。
  → cvd_bear_divergence 用 klines taker 构造【近似 CVD】= cumsum(2*taker_buy_quote_vol
    - quote_volume)，信号强度未必等同 coinglass 真 CVD，标注 source=CVD_APPROX。
- Go/No-Go 门控：脚本启动时读 reports/event_study_summary.csv，只有 verdict 含 GO
  且前向可测的 trigger 才启用（数据驱动，不硬编码）。
- MC 来自 CoinGecko；suspicious(时间漂移) 的候选跳过。
- live 衍生数据触发保持 DISABLED（宪法）：本脚本只用前向影子，不点火 live。

用法：
  python scripts/108_contract_monitor.py [--symbols ...] [--mc-force]
输出：
  reports/contract_monitor_candidates.csv（contract_alert_schema）
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from harness.lib.contract_anomaly_features import FeatureWindow, build_feature_table
from harness.lib.asset_identity_registry import AssetIdentityRegistry
from harness.lib.data_registry import paths
from harness.lib.market_cap_provider import MarketCapProvider
from harness.lib.regime_engine import assign_regime, btc_state, load_regimes, sp500_below_50d

# 路径单一真理源：data_registry / data_paths.yaml（禁止硬编码 emoji 漂移路径）
BINANCE_ROOT = Path(str(paths.binance_free.raw_1h))
RULES_PATH = PROJECT_ROOT / "config" / "contract_anomaly_rules.yaml"
SUMMARY_PATH = PROJECT_ROOT / "reports" / "event_study_summary.csv"
OUT_PATH = PROJECT_ROOT / "reports" / "contract_monitor_candidates.csv"
ACCUM_PATH = PROJECT_ROOT / "reports" / "forward_replay_returns.csv"
SNAPSHOT_DIR = PROJECT_ROOT / "data" / "raw" / "market_caps"
BASE_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
HOUR_MS = 3_600_000

# regime 标注数据源。SP500 停更超过 REGIME_STALE_DAYS → risk_off 判定降级（诚实边界）
SP500_PATH = Path(str(paths.coinglass.macro)) / "SP500.parquet"
REGIME_STALE_DAYS = 7

# VIX 门控数据源（118 每日拉取，FRED VIXCLS）。见 contract_anomaly_rules.yaml wash_cvd.vix_gate（v3，Owner 签批 2026-08-07）
VIX_PATH = Path(str(paths.coinglass.macro)) / "VIX.parquet"

# 前向可测的维度（binance_free_db 有）；其余 trigger 前向不可测 → 跳过
FORWARD_DIMS = {"klines", "cvd", "funding_ohlc"}

# 流动性门槛（用户硬约束：小资金进出自由）。候选 24h 成交额低于该值 → liquidity_ok=False。
# 影子模式下不硬跳过，只标注，人工审查时可见。
LIQUIDITY_MIN_USD = 1_000_000


def load_yaml(path: Path) -> dict:
    import yaml

    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_universe_symbols() -> list[str]:
    import json

    with (PROJECT_ROOT / "config" / "universe.json").open("r", encoding="utf-8") as f:
        data = json.load(f)
    disabled = set(data.get("disabled_pull_symbols") or [])
    # 与小时 puller 同口径：股票/商品代币不进日扫描（其 klines 只靠 218 周同步，小时链会陈旧）
    return [item["symbol"] for item in data["symbols"]
            if item["symbol"] not in BASE_SYMBOLS and item["symbol"] not in disabled]


def load_binance_dims(symbol: str, root: Path) -> dict[str, pd.DataFrame]:
    """binance_free_db → 与 load_dim_frames 同构的 dims（[timestamp ms, 源列]）。"""
    dims: dict[str, pd.DataFrame] = {}

    kl_path = root / "klines" / f"{symbol}.parquet"
    if kl_path.exists():
        kl = pd.read_parquet(kl_path)
        if "open_time" in kl.columns and "close" in kl.columns:
            kl = kl.rename(columns={"open_time": "timestamp"})
            kl["timestamp"] = pd.to_numeric(kl["timestamp"], errors="coerce")
            kl["close"] = pd.to_numeric(kl["close"], errors="coerce")
            kl["quote_volume"] = pd.to_numeric(kl["quote_volume"], errors="coerce")
            kl = kl.sort_values("timestamp").drop_duplicates(subset=["timestamp"], keep="last")
            dims["klines"] = kl[["timestamp", "close", "quote_volume"]]
            # 近似 CVD：累计 taker 净买入流量（主动买 - 主动卖）
            # 币安列名 taker_buy_quote_vol；coinglass 对照为 taker_buy_quote_volume
            tb_col = "taker_buy_quote_vol" if "taker_buy_quote_vol" in kl.columns else (
                "taker_buy_quote_volume" if "taker_buy_quote_volume" in kl.columns else None)
            if tb_col is not None:
                tb = pd.to_numeric(kl[tb_col], errors="coerce")
                net_flow = (2 * tb - kl["quote_volume"]).fillna(0.0)
                dims["cvd"] = pd.DataFrame({
                    "timestamp": kl["timestamp"].to_numpy(),
                    "cum_vol_delta": net_flow.cumsum().to_numpy(),
                })

    fund_path = root / "funding_aligned" / f"{symbol}.parquet"
    if fund_path.exists():
        fd = pd.read_parquet(fund_path)
        if "open_time" in fd.columns and "fundingRate_decimal" in fd.columns:
            fd = fd.rename(columns={"open_time": "timestamp", "fundingRate_decimal": "close"})
            fd["timestamp"] = pd.to_numeric(fd["timestamp"], errors="coerce")
            fd["close"] = pd.to_numeric(fd["close"], errors="coerce")
            fd = fd.sort_values("timestamp").drop_duplicates(subset=["timestamp"], keep="last")
            dims["funding_ohlc"] = fd[["timestamp", "close"]]
    return dims


def load_latest_oi_usd(symbol: str, root: Path) -> float | None:
    """binance oi 最新 sumOpenInterestValue（USD OI）。"""
    oi_path = root / "oi" / f"{symbol}.parquet"
    if not oi_path.exists():
        return None
    oi = pd.read_parquet(oi_path)
    if "sumOpenInterestValue" not in oi.columns:
        return None
    vals = pd.to_numeric(oi["sumOpenInterestValue"], errors="coerce").dropna()
    return float(vals.iloc[-1]) if not vals.empty else None


def latest_trigger_state(ft: pd.DataFrame, rule: dict) -> dict | None:
    """表尾（当前时点）是否满足触发条件；满足返回 {timestamp, feature, feature_value}。"""
    if ft.empty:
        return None
    feature = rule["feature"]
    if feature not in ft.columns:
        return None
    last_row = ft.iloc[-1]
    val = pd.to_numeric(last_row[feature], errors="coerce")
    if pd.isna(val):
        return None
    threshold = float(rule["threshold"])
    hit = bool(val >= threshold) if rule.get("direction", "above") == "above" else bool(val <= threshold)
    if not hit:
        return None
    pf = rule.get("price_filter")
    if pf:
        pcol = pf["feature"]
        if pcol in ft.columns:
            pv = pd.to_numeric(last_row[pcol], errors="coerce")
            if pd.isna(pv):
                return None
            ok = bool(pv >= float(pf["threshold"])) if pf.get("direction", "above") == "above" else bool(pv <= float(pf["threshold"]))
            if not ok:
                return None
    return {
        "timestamp": int(ft.index[-1]),
        "feature": feature,
        "feature_value": float(val),
    }


def load_prior_alerts(*extra: pd.DataFrame) -> pd.DataFrame:
    """冷却对照：已积累前向事件 + 本批已接纳行。按 (trigger, symbol) 取最近 ts。"""
    parts: list[pd.DataFrame] = []
    if ACCUM_PATH.exists():
        try:
            parts.append(pd.read_csv(ACCUM_PATH))
        except Exception:  # noqa: BLE001
            pass
    for df in extra:
        if df is not None and len(df):
            parts.append(df)
    if not parts:
        return pd.DataFrame(columns=["trigger", "symbol", "timestamp_ms"])
    out = pd.concat(parts, ignore_index=True)
    keep = [c for c in ("trigger", "symbol", "timestamp_ms") if c in out.columns]
    if len(keep) < 3:
        return pd.DataFrame(columns=["trigger", "symbol", "timestamp_ms"])
    out = out[keep].copy()
    out["timestamp_ms"] = pd.to_numeric(out["timestamp_ms"], errors="coerce")
    return out.dropna(subset=["timestamp_ms"])


def in_cooldown(prior: pd.DataFrame, trigger: str, symbol: str, ts: int,
                cooldown_h: float) -> bool:
    """同 trigger+symbol 距上次事件 < cooldown_h → True。同 ts 视为重复，也冷却。"""
    if prior is None or prior.empty or not cooldown_h or float(cooldown_h) <= 0:
        return False
    sub = prior[(prior["trigger"].astype(str) == str(trigger))
                & (prior["symbol"].astype(str) == str(symbol))]
    if sub.empty:
        return False
    last = float(pd.to_numeric(sub["timestamp_ms"], errors="coerce").max())
    if not np.isfinite(last):
        return False
    return (int(ts) - last) < float(cooldown_h) * HOUR_MS


def go_triggers(summary_path: Path, rules: dict) -> list[str]:
    """从 event_study_summary.csv 取 verdict=GO_LONG/GO_SHORT 且规则存在 的 trigger。

    精确匹配：'NO_GO' 含子串 'GO'，不能 str.contains('GO')。
    """
    if not summary_path.exists():
        print("[108] WARNING 无 event_study_summary.csv，Go/No-Go 门控无法判定 → 不启用任何 trigger")
        return []
    df = pd.read_csv(summary_path)
    go = df[df["verdict"].isin(["GO_LONG", "GO_SHORT"])]["trigger"].tolist()
    return [t for t in go if t in rules.get("triggers", {})]


def load_regime_state(binance_root: Path, sp500_path: Path):
    """加载 regime 判定所需状态（BTC 前向 + SP500 macro）。

    返回 (btc_dd, btc_above, btc_ts, sp_below, sp_ts, sp_last_ms)。
    SP500 停更降级由调用方处理：候选时点距 SP500 最后 bar 超阈值时，
    把 sp_below 置全 False（risk_off 不判定，只留 btc_recovery/default）。
    """
    btc = pd.read_parquet(binance_root / "klines" / "BTCUSDT.parquet")
    btc_close = pd.to_numeric(btc.set_index("open_time")["close"], errors="coerce").sort_index()
    btc_ts = btc_close.index.to_numpy(dtype=np.int64)
    btc_dd, btc_above = btc_state(btc_close)
    sp = pd.read_parquet(sp500_path)
    sp_idx = sp.index.to_numpy()  # datetime64[ms] → ms int
    sp_close = pd.Series(pd.to_numeric(sp["close"], errors="coerce").to_numpy(), index=sp_idx).sort_index()
    sp_ts = sp_close.index.to_numpy(dtype=np.int64)
    sp_below = sp500_below_50d(sp_close)
    sp_last_ms = int(sp_ts[-1]) if len(sp_ts) else None
    return btc_dd, btc_above, btc_ts, sp_below, sp_ts, sp_last_ms


def load_vix_state(vix_path: Path) -> pd.Series:
    """加载 VIX 日线（index=ms int UTC，close）。缺失/空 → 空 Series。"""
    if not vix_path.exists():
        return pd.Series(dtype=float)
    vix = pd.read_parquet(vix_path)
    idx = pd.DatetimeIndex(vix.index).tz_localize(None).normalize()
    close = pd.Series(pd.to_numeric(vix["close"], errors="coerce").to_numpy(), index=idx)
    close = close.sort_index().dropna()
    return pd.Series(close.to_numpy(dtype=float), index=close.index.to_numpy(dtype="datetime64[ms]").astype("int64"))


def vix_gate_state(vix_close: pd.Series, ts_ms: int, cfg: dict) -> dict:
    """VIX 门控判定（无前视）：候选时点 asof 日-1 的 VIX 收盘 vs 1y 滚动 q75。

    cfg: wash_cvd.vix_gate 段（quantile_window_days / quantile / asof_days_back）。
    返回 {status: low|high|NA, close, q75}；缺数据或窗口不足 → NA。
    """
    if vix_close.empty or not cfg.get("enabled"):
        return {"status": "NA", "close": np.nan, "q75": np.nan}
    window = int(cfg.get("quantile_window_days", 365))
    q = float(cfg.get("quantile", 0.75))
    back = int(cfg.get("asof_days_back", 1))
    asof_ms = ts_ms - back * 86_400_000
    idx = vix_close.index.to_numpy(dtype=np.int64)
    pos = int(np.searchsorted(idx, asof_ms, side="right") - 1)
    if pos < 0:
        return {"status": "NA", "close": np.nan, "q75": np.nan}
    close_at = float(vix_close.iloc[pos])
    # 滚动 q75：只用 ≤ asof 的窗口（asof 时点已知信息），min_periods = 1/3 窗口
    hist = vix_close.iloc[: pos + 1]
    minp = max(int(window * 0.33), 60)
    if len(hist) < minp:
        return {"status": "NA", "close": close_at, "q75": np.nan}
    q75 = float(hist.iloc[-min(window, len(hist)):].quantile(q))
    status = "high" if close_at > q75 else "low"
    return {"status": status, "close": close_at, "q75": q75}


def load_score_spec() -> dict | None:
    """读取 factor_funnel.yaml 的 forward_scores.score_vol 规格（2026-08-09 新增）。

    返回 None → 无规格（score 全 NA，候选链照常）。异常只打印 WARNING 不中断。
    """
    try:
        with (PROJECT_ROOT / "config" / "factor_funnel.yaml").open("r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        return cfg.get("forward_scores", {}).get("score_vol")
    except Exception as exc:  # noqa: BLE001
        print(f"[108] WARNING score 规格读取失败（score_vol 将置 NA）: {exc}")
        return None


def score_vol_at(kl: pd.DataFrame | None, event_ts_ms: int, trigger: str,
                 spec: dict | None) -> float | None:
    """事件时点 asof 的放量分数（纯标注，不改触发/候选集）。

    口径（grok 硬条件：与 scripts/213 feature_vol_ratio 完全一致）：
      qv24 = quote_volume.rolling(24).sum()
      ratio = qv24 / qv24.rolling(720, min_periods=24).median()
      score = capped_hinge(ratio, 1.0, 2.0)
    门控：spec 存在 且 status=FROZEN 且 trigger∈applicable_triggers
          且 event_ts >= forward_start；否则返回 None（NA）。
    任何异常 → None（绝不改变候选集）。
    """
    if spec is None or kl is None:
        return None
    try:
        if spec.get("status") != "FROZEN":
            return None
        fs = spec.get("forward_start")
        if not fs or event_ts_ms < int(pd.Timestamp(fs).timestamp() * 1000):
            return None
        if trigger not in spec.get("applicable_triggers", []):
            return None
        if "timestamp" in kl.columns and "quote_volume" in kl.columns:
            ts = pd.to_numeric(kl["timestamp"], errors="coerce")
            qv = pd.to_numeric(kl["quote_volume"], errors="coerce")
        else:
            return None
        mask = ts <= event_ts_ms  # asof：只用事件时点及之前的 bar
        qv = qv[mask]
        if len(qv) < spec.get("baseline_min_periods", 24):
            return None
        qv24 = qv.rolling(spec.get("qv_window_hours", 24)).sum()
        base = qv24.rolling(spec.get("baseline_window_hours", 720),
                            min_periods=spec.get("baseline_min_periods", 24)).median()
        ratio = (qv24 / base.replace(0, np.nan)).iloc[-1]
        if not np.isfinite(ratio) or ratio <= 0:
            return None
        from harness.lib.factor_funnel import capped_hinge
        score = float(capped_hinge(pd.Series([ratio]),
                                   lo=spec.get("lo", 1.0), hi=spec.get("hi", 2.0)).iloc[0])
        return None if not np.isfinite(score) else score
    except Exception:  # noqa: BLE001
        return None


def load_e29_score(binance_root: Path, symbols: list[str], vix_path: Path) -> pd.Series:
    """E29 本地冲击分（日度，asof）：z(alt 横截面 |24h ret| + 广度压力) − z(VIX 前收)。

    只用截至扫描时点的 bar（无前视）；缺失 symbol 跳过；返回 index = 日起点 ms int UTC。
    """
    rv_list: list[pd.Series] = []
    brd_list: list[pd.Series] = []
    for sym in symbols:
        p = binance_root / "klines" / f"{sym}.parquet"
        if not p.exists():
            continue
        kl = pd.read_parquet(p)
        if "close" not in kl.columns or "open_time" not in kl.columns:
            continue
        df = pd.DataFrame({
            "ts": pd.to_numeric(kl["open_time"], errors="coerce"),
            "close": pd.to_numeric(kl["close"], errors="coerce"),
        }).dropna().sort_values("ts")
        c = df["close"].to_numpy()
        ret24 = np.full(len(c), np.nan)
        ret24[24:] = c[24:] / c[:-24] - 1.0
        df["ret"] = ret24 * 100.0
        df["day"] = (df["ts"] / 86_400_000).astype("int64")
        day_abs = df.groupby("day")["ret"].apply(lambda s: float(np.nanmean(np.abs(s))))
        day_neg = df.groupby("day")["ret"].apply(lambda s: float(np.nanmean((s < -8.0))))
        rv_list.append(day_abs)
        brd_list.append(day_neg)
    if not rv_list:
        return pd.Series(dtype=float)
    rv = pd.concat(rv_list, axis=1).median(axis=1).sort_index()
    brd = pd.concat(brd_list, axis=1).mean(axis=1).sort_index()
    rv_std = rv.rolling(30, min_periods=15).std().replace(0, np.nan)
    local = rv / rv_std + 2.0 * brd
    lz = ((local - local.rolling(30, min_periods=15).mean())
          / local.rolling(30, min_periods=15).std().replace(0, np.nan))
    # 日计数 → ms int（与 VIX 索引对齐后再减）
    lz.index = lz.index.to_numpy(dtype=np.int64) * 86_400_000
    vix = load_vix_state(vix_path)
    if not vix.empty:
        vz = ((vix - vix.rolling(30, min_periods=15).mean())
              / vix.rolling(30, min_periods=15).std().replace(0, np.nan))
        out = (lz - vz).dropna()
    else:
        out = lz.dropna()
    return out


def e29_gate_state(score: pd.Series, ts_ms: int, cfg: dict) -> dict:
    """E29 环境标注（无前视，annotate-only）：候选时点 asof 前一日 score vs ±threshold。

    返回 {status: high|normal|low|NA, score, e29_ok}；e29_ok = (status==high) 仅标注。
    """
    if score.empty or not cfg.get("enabled"):
        return {"status": "NA", "score": np.nan, "e29_ok": None}
    thr = float(cfg.get("threshold", 0.5))
    back = int(cfg.get("asof_days_back", 1))
    asof_ms = ts_ms - back * 86_400_000
    idx = score.index.to_numpy(dtype=np.int64)
    pos = int(np.searchsorted(idx, asof_ms, side="right")) - 1
    if pos < 0:
        return {"status": "NA", "score": np.nan, "e29_ok": None}
    s = float(score.iloc[pos])
    status = "high" if s > thr else ("low" if s < -thr else "normal")
    return {"status": status, "score": s, "e29_ok": (status == "high")}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbols", default=None, help="逗号分隔子集（默认 universe 山寨池）")
    parser.add_argument("--mc-force", action="store_true", help="强制刷新 MC 缓存")
    parser.add_argument("--min-liquidity-usd", type=float, default=LIQUIDITY_MIN_USD,
                        help="24h 成交额最低门槛（美元）")
    args = parser.parse_args()

    rules = load_yaml(RULES_PATH)
    enabled = go_triggers(SUMMARY_PATH, rules)
    if not enabled:
        print("[108] 无已启用 trigger（前向可测 + GO）。退出。")
        return
    print(f"[108] Go/No-Go 门控启用 triggers: {enabled}")

    symbols = [s.strip() for s in args.symbols.split(",")] if args.symbols else load_universe_symbols()
    registry = AssetIdentityRegistry.from_project_config()
    provider = MarketCapProvider(registry, cache_dir=SNAPSHOT_DIR)
    if not provider.refresh(force=args.mc_force):
        print(f"[108] MC 刷新失败: {provider._last_error}")
        return
    win = FeatureWindow()

    # regime 标注（btc_recovery 用 BTC 前向数据；risk_off 依赖 SP500，停更则降级）
    try:
        btc_dd, btc_above, btc_ts, sp_below, sp_ts, sp_last_ms = load_regime_state(BINANCE_ROOT, SP500_PATH)
    except Exception as exc:  # BTC/SP500 任一缺失 → regime 整体降级，不影响候选流
        print(f"[108] WARNING regime 状态加载失败（标注将降级为 default）: {exc}")
        btc_dd = btc_above = btc_ts = sp_below = sp_ts = np.array([], dtype=np.int64)
        sp_last_ms = None
    regime_cfg = load_regimes()
    sp500_stale_ms = int(pd.Timedelta(days=REGIME_STALE_DAYS).total_seconds() * 1000)

    # VIX 门控状态（wash_cvd.vix_gate，v3；缺失 → 全 NA 标注，不影响候选流）
    try:
        vix_close = load_vix_state(VIX_PATH)
    except Exception as exc:
        print(f"[108] WARNING VIX 门控状态加载失败（vix 标注将置 NA）: {exc}")
        vix_close = pd.Series(dtype=float)
    vix_cfg = rules.get("triggers", {}).get("wash_cvd", {}).get("vix_gate", {})
    # E29 本地冲击环境标注（2026-08-09 Owner 签批，annotate-only 不改触发）
    try:
        e29_score = load_e29_score(BINANCE_ROOT, symbols, VIX_PATH)
    except Exception as exc:  # noqa: BLE001
        print(f"[108] WARNING E29 状态加载失败（e29 标注将置 NA）: {exc}")
        e29_score = pd.Series(dtype=float)
    e29_cfg = rules.get("triggers", {}).get("wash_cvd", {}).get("e29_gate", {})
    score_spec = load_score_spec()  # 2026-08-09 连续打分标注（未冻结→NA）

    rows = []
    n_cooled = 0
    prior = load_prior_alerts()
    skipped_dims = set()
    for sym in symbols:
        dims = load_binance_dims(sym, BINANCE_ROOT)
        ft = build_feature_table(dims, win)
        if len(ft) < 720:
            continue  # 不足 30d 特征窗口
        # 流动性：最近 24 根 kline 的 quote_volume 之和（≈24h 成交额 USD）
        liq_24h = None
        kl = dims.get("klines")
        if kl is not None and len(kl):
            qv = pd.to_numeric(kl["quote_volume"], errors="coerce").dropna()
            if len(qv):
                liq_24h = float(qv.iloc[-24:].sum())
        liq_ok = liq_24h is not None and liq_24h >= args.min_liquidity_usd
        oi_usd = load_latest_oi_usd(sym, BINANCE_ROOT)
        mc_res = provider.market_cap_usd(sym)
        for tname in enabled:
            rule = rules["triggers"][tname]
            hit = latest_trigger_state(ft, rule)
            if hit is None:
                continue
            cd_h = float(rule.get("cooldown_hours", 0) or 0)
            if in_cooldown(prior, tname, sym, int(hit["timestamp"]), cd_h):
                n_cooled += 1
                continue
            if mc_res is None or mc_res.suspicious:
                continue  # MC 未覆盖或漂移 → 跳过
            oi_mc = (oi_usd / mc_res.market_cap_usd) if (oi_usd and mc_res.market_cap_usd > 0) else None
            # regime 标注：SP500 停更超阈值 → risk_off 降级（btc_recovery/default 仍有效）
            reg_status = "OK"
            eff_sp = sp_below
            if sp_last_ms is not None and (hit["timestamp"] - sp_last_ms) > sp500_stale_ms:
                eff_sp = np.zeros(len(sp_ts), dtype=bool)
                reg_status = f"SP500_STALE since {pd.Timestamp(sp_last_ms, unit='ms', tz='UTC'):%Y-%m-%d}"
            reg = "default"
            if len(btc_ts) and len(eff_sp) == len(sp_ts):
                reg = assign_regime(
                    np.array([hit["timestamp"]], dtype=np.int64),
                    btc_dd, btc_above, btc_ts, eff_sp, sp_ts, regime_cfg,
                )[0]
            # VIX 门控标注（wash_cvd 专用，annotate 不硬跳；vix_high → 研究建议跳过）
            vg = vix_gate_state(vix_close, int(hit["timestamp"]), vix_cfg)
            vix_status, vix_close_val, vix_q75 = vg["status"], vg["close"], vg["q75"]
            vix_gate_ok = None if vix_status == "NA" else (vix_status == "low")
            vix_note = ""
            if vix_status == "high":
                vix_note = " | vix_high 研究建议跳过（123 VIX 门控，Owner 签批 2026-08-07），影子保留观察"
            # E29 环境标注（annotate-only）
            eg = e29_gate_state(e29_score, int(hit["timestamp"]), e29_cfg)
            e29_note = ""
            if eg["status"] == "high":
                e29_note = " | e29_high 本地冲击环境（211，研究标注）"
            elif eg["status"] == "low":
                e29_note = " | e29_low 全球风险环境（研究标注）"
            # 连续打分标注（score_vol，2026-08-09；纯标注不改触发/候选集；未冻结→NA）
            score_vol = score_vol_at(kl, int(hit["timestamp"]), tname, score_spec)
            rows.append({
                "schema_version": "v1",
                "alert_id": f"{tname}_{sym}_{hit['timestamp']}",
                "trigger": tname,
                "symbol": sym,
                "timestamp_ms": hit["timestamp"],
                "feature_value": hit["feature_value"],
                "direction": rule.get("signal_direction", "Long" if tname.endswith("bear_divergence") else "Short"),
                "regime": reg,
                "regime_status": reg_status,
                "vix_status": vix_status,
                "vix_close": vix_close_val,
                "vix_q75": vix_q75,
                "vix_gate_ok": vix_gate_ok,
                "market_cap_usd": mc_res.market_cap_usd,
                "mc_suspicious": mc_res.suspicious,
                "oi_to_mc_ratio": oi_mc,
                "liquidity_24h_usd": liq_24h,
                "liquidity_ok": liq_ok,
                "identity_gate_status": mc_res.mapping_status,
                "score_vol": score_vol,
                "e29_status": eg["status"],
                "e29_score": eg["score"],
                "e29_ok": eg["e29_ok"],
                "source": "CVD_APPROX",
                "notes": "前向影子（binance_free_db）；CVD 为 klines taker 近似" + vix_note + e29_note,
            })
            prior = pd.concat(
                [prior, pd.DataFrame([{"trigger": tname, "symbol": sym,
                                       "timestamp_ms": int(hit["timestamp"])}])],
                ignore_index=True,
            )

    if rows:
        df = pd.DataFrame(rows)
        # E32 拥挤度标注：本批 wash_cvd 候选在 ±window_hours 内的并发数（annotate-only）
        crowd_cfg = rules.get("triggers", {}).get("wash_cvd", {}).get("crowd_gate", {}) or {}
        if crowd_cfg.get("enabled", False):
            win_ms = int(float(crowd_cfg.get("window_hours", 2)) * 3_600_000)
            iso_max = int(crowd_cfg.get("isolated_max", 2))
            crd_min = int(crowd_cfg.get("crowded_min", 5))
            wash_mask = df["trigger"].astype(str) == "wash_cvd"
            ts_w = pd.to_numeric(df.loc[wash_mask, "timestamp_ms"], errors="coerce").to_numpy(dtype=np.int64)
            crowd_vals = np.full(len(df), np.nan)
            crowd_status = np.array(["NA"] * len(df), dtype=object)
            if len(ts_w):
                order = np.argsort(ts_w)
                ts_s = ts_w[order]
                counts = np.zeros(len(ts_w), dtype=int)
                for i, t in enumerate(ts_w):
                    lo = int(np.searchsorted(ts_s, t - win_ms, side="left"))
                    hi = int(np.searchsorted(ts_s, t + win_ms, side="right"))
                    counts[i] = hi - lo
                idx_wash = np.flatnonzero(wash_mask.to_numpy())
                for j, ix in enumerate(idx_wash):
                    c = int(counts[j])
                    crowd_vals[ix] = c
                    if c <= iso_max:
                        crowd_status[ix] = "isolated"
                    elif c >= crd_min:
                        crowd_status[ix] = "crowded"
                    else:
                        crowd_status[ix] = "normal"
            df["crowd_count"] = crowd_vals
            df["crowd_status"] = crowd_status
            # notes 追加
            notes = df["notes"].fillna("").astype(str).to_numpy()
            for i, st in enumerate(crowd_status):
                if st == "isolated":
                    notes[i] += " | crowd_isolated 研究偏好（E32）"
                elif st == "crowded":
                    notes[i] += " | crowd_crowded 研究建议降权/跳过（E32 cascade）"
            df["notes"] = notes
        else:
            df["crowd_count"] = np.nan
            df["crowd_status"] = "NA"

        df.to_csv(OUT_PATH, index=False)
        print(f"[108] 写入 {OUT_PATH}  候选={len(rows)}  冷却跳过={n_cooled}")
        for _, r in df.iterrows():
            print(f"  {r['trigger']:24s} {r['symbol']:14s} ts={pd.Timestamp(r['timestamp_ms'], unit='ms', tz='UTC'):%m-%d %H:%M} "
                  f"regime={str(r['regime']):12s} feat={float(r['feature_value']):.2f} OI/MC={r['oi_to_mc_ratio'] if pd.notna(r['oi_to_mc_ratio']) else float('nan'):.3f} "
                  f"MC=${float(r['market_cap_usd']):,.0f} 24hVol=${float(r['liquidity_24h_usd']) if pd.notna(r['liquidity_24h_usd']) else 0:,.0f} "
                  f"liq_ok={r['liquidity_ok']} crowd={r.get('crowd_status','NA')} score_vol={r['score_vol'] if r['score_vol'] is not None else 'NA'}")
    else:
        print(f"[108] 当前无触发候选（扫描 {len(symbols)} symbols，冷却跳过={n_cooled}）")


if __name__ == "__main__":
    main()
