r"""235_macro_synth_refresh.py — DXY / VIX_SYNTH 断供修复（流程升级 P0，2026-08-22）。

背景（ultracode 工作流②盘点）：DXY.parquet 与 VIX_SYNTH.parquet 停在 2026-06-27——写入者是
旧 alpha_hive 的 download_macro_data.py，旧系统订阅死亡后 V3 无人生成它们。两者是 Q4 主槽
环境层（E24b 双源仲裁/E27 美元轴）的关键输入。本脚本移植生成逻辑并接入 118 每日链：

- VIX_SYNTH = SP500 20 日实现波动率年化×100（与旧公式逐行一致；SP500.parquet 由 118 日更，
  可全量重建无外部依赖）。⚠️ 台账更正：VIX_SYNTH 是 **SPX 已实现波动率**，非"山寨合成构造"
  （E24b 行已同步修正）——E24b 结论重述为"隐含(VIX)高=短视野否决 vs 实现(RV)高=168h 放大器"。
- DXY = akshare 新浪 UDI 美元指数日 OHLC（与存量文件同源同量级 ~35-37，实测可续接）。

用法：python scripts/235_macro_synth_refresh.py（幂等合并）；挂 AlphaHiveV3_Macro_Refresh 之后。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from harness.lib.data_registry import paths  # noqa: E402

MACRO_DIR = Path(str(paths.coinglass.macro))
HOUR_MS = 3_600_000


def rebuild_vix_synth() -> tuple[int, str]:
    """SP500.parquet → 20d 实现波率年化（旧 download_macro_data.compute_synthetic_vix 同式）。"""
    sp = MACRO_DIR / "SP500.parquet"
    if not sp.exists():
        return 0, "SP500.parquet 缺失"
    d = pd.read_parquet(sp)
    close = pd.to_numeric(d["close"], errors="coerce").dropna()
    close.index = pd.DatetimeIndex(close.index).tz_localize(None).normalize()
    ret = close.pct_change()
    rv = ret.rolling(20, min_periods=10).std() * np.sqrt(252) * 100
    out = rv.to_frame(name="close")
    fp = MACRO_DIR / "VIX_SYNTH.parquet"
    out.to_parquet(fp)
    return int(out.dropna().shape[0]), f"重建至 {out.index.max():%Y-%m-%d}"


def refresh_dxy() -> tuple[int, str]:
    """akshare 新浪 UDI → 合并 DXY.parquet（增量）。"""
    import akshare as ak

    df = ak.index_us_stock_sina(symbol="UDI")
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date").sort_index()
    new = pd.DataFrame({
        "close": pd.to_numeric(df["close"], errors="coerce"),
        "open": pd.to_numeric(df["open"], errors="coerce"),
        "high": pd.to_numeric(df["high"], errors="coerce"),
        "low": pd.to_numeric(df["low"], errors="coerce"),
    })
    fp = MACRO_DIR / "DXY.parquet"
    if fp.exists():
        old = pd.read_parquet(fp)
        merged = pd.concat([old, new])
        merged = merged[~merged.index.duplicated(keep="last")].sort_index()
        # 量级断点守卫（源改版检测）：新段中位与老段末位差 >50% → 拒绝写盘并报错
        tail_old = float(pd.to_numeric(old["close"], errors="coerce").dropna().iloc[-1])
        head_new = float(new["close"].dropna().iloc[0]) if new["close"].notna().any() else np.nan
        if np.isfinite(head_new) and abs(head_new / max(tail_old, 1e-9) - 1) > 0.5:
            return 0, f"拒绝写盘：新源量级 {head_new} 与存量尾值 {tail_old} 差异 >50%（疑似源改版）"
    else:
        merged = new
    merged.to_parquet(fp)
    return len(merged), f"续接至 {merged.index.max():%Y-%m-%d}"


def main() -> int:
    n_v, msg_v = rebuild_vix_synth()
    print(f"[235] VIX_SYNTH: {n_v} 行（{msg_v}）")
    try:
        n_d, msg_d = refresh_dxy()
        print(f"[235] DXY: {n_d} 行（{msg_d}）")
    except Exception as exc:  # noqa: BLE001
        print(f"[235] DXY 失败（不阻塞 VIX_SYNTH）: {exc}")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
