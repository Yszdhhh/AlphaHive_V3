# 230 path_eff S1 Holdout

- date: 2026-08-12 14:06 UTC
- source: `lab_geometry_crowd_227_events.csv`
- conf4 events: 2280 · cut_ts=2025-12-21 13:00:00+00:00
- **形态选择仅 select；eval 一次**

## Select 三分位

```
 bin   n     mean      med    ci_lo    ci_hi
 low 608 0.063968 0.026265 0.042024 0.088310
 mid 607 0.036650 0.014982 0.021183 0.055434
high 607 0.020529 0.013716 0.009414 0.032133
```

### 选中形态 = **low**（规则：select CI 下界最大）

## Eval（选中形态一次评）

| 项 | 值 |
|---|---|
| n | 182 |
| mean r168 | 13.60% |
| median | 0.63% |
| CI | [5.39%, 22.37%] |
| mean net27 | 13.06% |
| eval 半段 mean | 24.25% / 5.61% 同向正=True |

## 门控

- n_ge_80: True
- ci_lo_gt_0: True
- med_ge_0: True
- net27_gt_0: True
- chosen_is_low: True
- eval 半段同向: True

| **S1_PASS (stats)** | **True** |
| **PAPER_CANDIDATE (S1 + chosen=low 预声明偏好)** | **True** |

## 纪律

- 不宣布 historical_pass / live
- 纸面候选仍需 Owner 签批进 143 账户规则
- 若 chosen≠low：记录为数据驱动形态，**不得**无预注册就当主规格
