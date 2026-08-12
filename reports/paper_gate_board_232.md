# 纸面交易资格看板 232

- date: 2026-08-12 14:06 UTC
- 规则：全部门控通过才标 **PAPER_READY_NOTIFY**；否则继续实验室

| ID | 名称 | 报告存在 | 关键摘录 | 纸面？ |
|---|---|---|---|---|
| CONF4_BASE | wash + 4h confirm（主规格，binance 复测） | True | 已在 143 账户 C 影子 — 非新接线 | **lab** |
| CROWD_ISOLATED | conf4 × 孤立（非级联） | True | annotate-only 增强，不单独开账户 | **lab** |
| PATH_EFF_LOW | conf4 × path_eff 低（曲折吸筹） | True | PAPER_CANDIDATE=True | **PAPER_READY_NOTIFY** |
| MFE4H_T3 | conf4 × mfe4h 顶三分位（可执行） | True | PAPER_CANDIDATE=False | **lab** |
| S014_SPARSE | s014 稀疏 funding | True | S0 WEAK (fund < cost) | **lab** |

## 通知区

### ⚠ 达到纸面候选门槛（需 Owner 签批进 143）

- **PATH_EFF_LOW**: conf4 × path_eff 低（曲折吸筹） — E33；看 S1 报告

## 推荐组合（研究栈，非自动 paper）

1. **触发**：wash_cvd + 4h 确认（既有）
2. **降权/跳过**：crowd_crowded、vix_high
3. **偏好**：crowd_isolated + 低 path_eff（待 S1）+ 低流动性层
4. **禁止**：s014/s018 funding 方向或高频截面
