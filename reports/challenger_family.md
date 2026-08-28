# S1 挑战者：volume_participation 冻结（214，一次时间 holdout）

- family：volume_participation | 生成：2026-08-22 07:42 UTC
- 切分：前 80% train / 后 20% holdout（按事件时间，非打乱）
- 标签：24h 成本后净收益；holdout 只评估选中形态一次

## train 形态选择

| 形态 | IC | uplift | n |
|---|---|---:|---:|
| capped_hinge(1,2) | +0.130 | +2.56% | 1078 |
| log_ratio | +0.131 | +2.81% | 899 |

## holdout 一次评估（选中形态，v2 净超额口径）

| 形态 | IC | uplift(参考) | 高组净超额 | 净超额 6h 聚类 CI（主判据） | n | 判定 |
|---|---|---:|---:|---:|---:|---|
| log_ratio | +0.053 | +0.30% | +1.16% | [-2.09, +5.58] | 46/91 | **NO_GO/UNDERPOWERED** |

> v2 口径说明（Owner 决议 2，2026-08-22）：主判据 = 高组相对随机横截面基线（asof，50 symbol/时点）的净超额聚类 CI 下限 > 0——与 S2 前向判决同源；uplift（高−低配对差）降为参考列。同模板存量 s018/E33 按机械规则回溯复评：复评不过 → 一律降 shadow-review 无例外。

## 冻结提案

- family：volume_participation | 形态：log_ratio
- forward_start：不适用
- 激活动作（Owner 签批后）：config/factor_funnel.yaml score_vol.status → FROZEN + 填 forward_start
- 激活后：108/109 自动开始标注与分桶前向积累（纯标注，不改触发/verdict/纸面）

## 纪律

- S1 通过只授予冻结规格资格，不授予历史结论；前向 30/60-100 事件块才是唯一确认。
- 若 NO_GO/UNDERPOWERED：FAM-001 记台账后关闭，禁止换皮重测（除非新数据/新机制）。
