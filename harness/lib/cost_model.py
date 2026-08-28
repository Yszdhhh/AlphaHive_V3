"""cost_model — 成本单一真理源（流程升级规格工单 S4，2026-08-22）。

背景（workflow_upgrade_spec §5 fatal 记录）：成本常量以三种写法散布 ≥11 个研究脚本，
且同名反义（COST_RT 在 229 是 0.0027、在 s017 系列是 0.0054）——口径漂移是真实事故源。

口径纪律：
- STAT_ANCHOR_BPS = 27（单边宪法锚，HANDOFF §5.4 / CURRENT.md 锁定，改动需 Owner 签批）
  这是统计检验的【法定唯一主列】。217 实测往返中位 16.2bps 与 216 悲观 131bps 双边
  只能作为【参照列】并排展示，禁止替代主列做准入/判决。
- 单位显式化：pct_points 用于百分比序列（如 ret_24h*100 后减 0.27），
  frac 用于小数收益率序列。禁止调用方自行换算。

待替换注册表（替换一处删一行）：
  scripts/213_factor_sandbox.py L172 ✅ 已接
  scripts/214_factor_challenger.py L89 ✅ 已接
  scripts/225_lab_multi_s0.py COST_PESS、227_lab_geometry_crowd.py COST、
  229_recovery_speed_s0.py COST_RT、231_mfe4h_executable_s0.py、
  s017_deconcentrate.py / s017_expand_diagnose.py COST_RT、
  kb_probe_quick.py boot_ci 样板 —— 未接（一次性 lab 脚本，随下次改动顺带迁移）
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRICTION_CONFIG = PROJECT_ROOT / "config" / "friction_config.yaml"

STAT_ANCHOR_BPS = 27.0          # 宪法锚：统计检验法定主列（单边）
MEASURED_ROUNDTRIP_BPS = 16.2   # 参照列：aggTrades realized spread 中位（217）
PESSIMISTIC_ROUNDTRIP_BPS = 131.0  # 参照列：friction_config 悲观上界（216 报告）


@lru_cache(maxsize=1)
def friction_cfg() -> dict:
    """friction_config.yaml 原样加载（分层滑点/点差 fallback 等，供细粒度消费者）。"""
    with FRICTION_CONFIG.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def stat_anchor(pct_points: bool = False, side: str = "one") -> float:
    """统计检验默认成本。

    - pct_points=True → 返回百分点单位（0.27），用于百分比收益序列
    - pct_points=False → 返回小数单位（0.0027），用于小数收益序列
    - side='one' 单边锚（27bps）；'round' 往返（54bps）——仅限明确需要往返口径处，
      主判决列保持单边锚与现行 213/214 口径一致
    """
    bps = STAT_ANCHOR_BPS * (1.0 if side == "one" else 2.0)
    return bps / 100.0 if pct_points else bps / 10_000.0


def reference_costs() -> dict:
    """参照列（只展示不判决）：实测/悲观往返成本，单位 bps。"""
    return {"measured_rt_bps": MEASURED_ROUNDTRIP_BPS,
            "pessimistic_rt_bps": PESSIMISTIC_ROUNDTRIP_BPS}
