# 纸面候选通知：PATH_EFF_LOW（E33）

**状态：PAPER_CANDIDATE = True（S1 统计门控全过）**  
**非 historical_pass / 非 live。是否接入 143 由 Owner 签批。**

## 组合定义（可执行）

| 层 | 规则 | 时点 |
|---|---|---|
| 触发 | wash_cvd（既有：washout + cvd_div 确认） | T0 |
| 几何过滤 | 事件前 24h `path_eff` 落在 **低三分位**（select 冻结阈值） | T0 已知，无前视 |
| 入场确认 | 4h 反弹确认 `r4>0`（E18） | T0+4h |
| 持有 | 既有 168h / 账户 C 规则 | — |
| 成本 | 27bps RT 悲观；报告 net 仍正 | — |
| 叠加建议 | prefer `crowd_isolated`；skip `crowd_crowded` / `vix_high`（annotate） | 扫描时 |

## S1 证据摘要（230）

- Select：low 档 CI 下界最高（mean 6.4%）  
- Eval：**n=182** mean **+13.6%** med **+0.63%** CI **[+5.4%, +22.4%]** net27 **+13.1%**  
- Eval 半段同向正：True  

## 风险

- med 仅略正（0.63%）：尾部驱动可能仍在 → 纸面阶段盯 **中位数/最大回撤**  
- 2025 后 conf4 整体偏弱 → 影子期预期下修  
- path_eff 计算依赖 1h 路径；需与 108 特征同源实现  

## 建议 Owner 动作

1. **签批** 后：在 143 增加账户变体（如 **C_path**）或对账户 C 加 soft filter  
2. 或先 **annotate-only** 两周：候选 CSV 增加 `path_eff_bin`，不改变成交  
3. 拒绝：继续只跑基线 conf4  

## 实现状态

| 项 | 状态 |
|---|---|
| S1 报告 | `path_eff_s1_holdout_230.md` |
| 108 crowd annotate | 已接线（config `crowd_gate`） |
| path_eff 实时特征进 108 | **待签批后做**（本轮未改成交逻辑） |
| 143 账户 | **未改**（等你） |
