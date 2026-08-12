# 231 可执行 4h-MFE S0（无 12h 前视）

- date: 2026-08-12 14:06 UTC
- conf4 n=2280 · T3 n=760
- 特征：事件后 **仅 4h** 已实现 MFE（确认时点可得）

## 结果

| 组 | n | mean r168 | CI | med |
|---|---:|---:|---|---:|
| all conf4 | 2280 | 4.36% | [3.29,5.55] | 1.34% |
| mfe4h T3 | 760 | 10.34% | [7.90,13.45] | 4.99% |

- uplift T3−all: **5.98pp** CI[3.14,9.13]
- residual uplift (ctrl r4): **2.46pp** CI[-0.62,5.34]
- pre2025 / post2025 T3 mean: 10.34% / 10.34% same_pos=True
- T3 mean net27: 9.80%

## 门控

- t3_ci_lo_gt_0: True
- t3_med_ge_0: True
- uplift_ge_0p75pp: True
- residual_uplift_ci_gt_0: False
- time_split_same_pos: True
- n_t3_ge_80: True
- net27_gt_0: True

| S0_INTERESTING | True |
| **PAPER_CANDIDATE (全部门控)** | **False** |

## 说明

- 相对 229 的 12h MFE：本规格 **可在 T+4h 确认时计算**，无额外前视
- 仍非 historical_pass；接线 143 需 Owner
