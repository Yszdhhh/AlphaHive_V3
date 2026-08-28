"""event_study.bootstrap_ci 聚类模式 + 109 decay_monitor v2 的回归测试（M1/M2 工单）。

锁住：
1. 聚类 bootstrap：桶内完全相关的合成数据上，聚类 CI 必须宽于 i.i.d. CI（覆盖同期相关）；
   簇数 <10 自动回退 i.i.d.。
2. decay_monitor v2：均匀衰减场景（块均值远低于 μ_ref）必须触发 CUSUM 预警
   （旧实现块内均值中心化对此失明——2025 式死亡漏报的根因）；asof 基线标注正确。
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from harness.lib.event_study import bootstrap_ci  # noqa: E402

HOUR_MS = 3_600_000
T0 = 1_700_000_000_000


def _load_109():
    spec = importlib.util.spec_from_file_location("m109_v2test", PROJECT_ROOT / "scripts" / "109_forward_replay.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["m109_v2test"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_bootstrap_ci_cluster_wider_than_iid():
    # T0 对齐 6h 边界（桶键 = ts//6h 才能每桶恰好落一个键）
    T0_ALIGNED = (T0 // (6 * HOUR_MS)) * (6 * HOUR_MS)
    rets, ts = [], []
    for b in range(12):
        v = 5.0 if b % 2 == 0 else -5.0
        rets += [v] * 3
        ts += [T0_ALIGNED + b * 6 * HOUR_MS + k * HOUR_MS for k in range(3)]
    rets = np.array(rets, dtype=float)
    ts = np.array(ts, dtype=np.int64)
    base = np.zeros(500)
    ci_c = bootstrap_ci(rets, base, n_boot=800, seed=1, event_ts=ts)
    ci_i = bootstrap_ci(rets, base, n_boot=800, seed=1)
    assert ci_c["mode"] == "cluster" and ci_c["n_clusters"] == 12
    width_c = ci_c["ci_hi"] - ci_c["ci_lo"]
    width_i = ci_i["ci_hi"] - ci_i["ci_lo"]
    assert width_c > width_i * 1.3, f"cluster width {width_c:.2f} should exceed iid {width_i:.2f}"


def test_bootstrap_ci_cluster_fallback_small_clusters():
    rets = np.array([1.0] * 9 + [-1.0] * 9)
    ts = np.array([T0 + i * 6 * HOUR_MS for i in range(18)])  # 18 桶但只有 2 个事件/桶 → 18 簇 OK
    # 构造 <10 簇：所有事件挤进 5 个桶
    ts5 = np.array([T0 + (i % 5) * 6 * HOUR_MS for i in range(18)])
    ci = bootstrap_ci(rets, np.zeros(100), n_boot=200, seed=2, event_ts=ts5)
    assert ci["mode"] == "iid"  # 5 簇 <10 → 回退


def test_decay_monitor_v2_catches_uniform_decay():
    m = _load_109()
    # 两个完整块：块1 健康（+1.2%），块2 均匀衰减（-3.0%）；基线恒 0
    rows = []
    for i in range(60):
        ret = 1.2 if i < 30 else -3.0
        rows.append({"symbol": "X", "timestamp": T0 + i * 25 * HOUR_MS, "ret_24h": float(ret)})
    cand = pd.DataFrame(rows)
    base = np.zeros(300)
    out = "\n".join(m.decay_monitor(cand, base, block=30, base_ts=np.full(300, T0), mu_ref=0.30))
    assert "asof 基线均值" in out
    assert "CUSUM 向下预警触发" in out, "均匀衰减必须触发 CUSUM（旧实现失明的场景）"
    assert "CI(聚类·主)" in out and "CI(iid·参照)" in out
    assert "GO_LONG" in out  # 块1 健康
    assert "GO_SHORT" in out  # 块2 均匀衰减且聚类 CI 全负


def test_decay_monitor_v2_watch_streak_and_redline():
    m = _load_109()
    # 三个块：均值 +0.1%（低于 μ_ref=0.30 但 CI 跨零）×3 → watch 提示出现，但无"衰退预警（块级）"
    rows = [{"symbol": "X", "timestamp": T0 + i * 25 * HOUR_MS, "ret_24h": 0.1} for i in range(90)]
    cand = pd.DataFrame(rows)
    base = np.zeros(300)
    out = "\n".join(m.decay_monitor(cand, base, block=30, base_ts=np.full(300, T0), mu_ref=0.30))
    assert "watch 提示" in out          # 低于预期 → 限缩提示
    assert "衰退预警（块级" not in out  # 红线：CI 跨零不触发退役级预警
