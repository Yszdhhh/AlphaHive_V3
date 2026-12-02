# AlphaHive V3 墓地：已证伪方向先验

本文件是已证伪方向的单一真理源。研究提示词只能引用或注入本文件的约束，不得在其它位置复制一份可漂移的墓地正文。

## 1. Phase-1 七因子：全 HARD_FAIL

以下七个因子在 Phase-1 全部标记为 `HARD_FAIL`，不是待调参或待优化的因子选择问题：

- `ls_divergence_ewm`
- `ls_divergence_rank`
- `vvc_coupling`
- `lcs_susceptibility`
- `funding_level`
- `s0_combo`
- `ls_div_from_panels`（真背离）

绑定约束是交易结构（换手）与 OOS 统计功效天花板，不是因子选择。任何回看结果都不能把这些因子重新包装成可交易方向机制。

## 2. 主观量化线

固定做空 ETH 残差全样本加 10.27%，但 Sharpe 仅 0.229，结论是 beta 而不是 alpha。机械方向择时已被干净证伪：越择时越亏。底盘是 sound 的，但底盘本身不产生 alpha。

## 3. Carry / 庄家-费率

Carry / 庄家-费率机制已实测证伪：在“该赢的拥挤空头 regime”反而亏钱。`funding_level` 的 gross 边为真，但死于换手；`carry_event_probe = NO-GO`。

## 4. 总定性与历史坑

价格/衍生品数据没有可系统化收割的方向 alpha，已三次独立确认。另记 funding 100× 单位坑：P0、`exec_planner`、carry 已各咬过一次，合计三次；任何新研究必须先核对单位，不能默认可信。

墓地中的方向包括：carry/庄家-费率、跟随聪明钱、机械方向择时。它们不得作为交易机制建议复活。

## 5. wash_cvd 基础信号（E01）— 2026-11-02 退役

- **前向 168 事件（2026-08-06→09-11）四个 horizon 全部 CI 上界 < 0**：
  24h 超额 -1.06% CI[-1.73,-0.36]、72h -2.09% CI[-3.51,-0.43]、168h -2.75% CI[-5.07,-0.26]；4h 仅 INCONCLUSIVE。
- CUSUM S⁻ 11.07（阈值 4.5）；首个 30 事件块聚类 CI 上界 -1.99%。
- 历史 n=1348 的 24h +1.31% CI[+0.66,+1.63] **未在前向复现**；子触发 wash_cvd 24h -1.83%（胜率 25%）、cvd_bear -0.71%（胜率 42%）。
- **不得**以"换个 horizon / 翻转做空 / 加确认"复活母边：翻转做空属于事后 regime 拟合（2023-08→2025-08 历史仍为 +1.11% t=3.87）。
- 连带：158/109/143 前向链于 2026-09-12 停摆并非事故，但状态未登记——本次正式封存，三任务保持 Disabled。
- 参考：tmp/ahv3_shadow/reports/forward_replay_report.md、paper_trade_report.md

## 6. 新上市 washout × 4h 确认（E19 / s009 / 策略 D）— 2026-11-21 退役

- **前向全结算 n=318（2026-08-09→11-21，`reports/newlisting_candidates.csv`）彻底证伪**：单笔净均值 `-2.75%`、累计净亏损 `-$8,739.83`（其中 `paper_trade_report.md` 冻结停更于 `2026-09-12` 时 `+$534.28/88笔`，停更后其余 `230` 笔净亏 `-$9,274.12`，最大回撤 `-89.1%`）。
- 印证 `reports/backtest_diagnostic_20260821.md` 全池复测（`+0.25%/笔 t=0.52`）结论：历史 `+5.82%` 主要源于上币热潮期幸存者偏差与毛收益口径，在熊市新币持续解锁失血下均值归负。
- 处置：正式退役封存；`AlphaHiveV3_Paper_Trade` 与 `AlphaHiveV3_Forward_Replay` 保持 `Disabled`，不再重开或调参复活。
