# AlphaHive V3 — 现行日链（2026-08-13）

个人中低频研究/影子。**不碰真钱。** Owner 唯一签批人。

## 日链（只认这条）

`108` 扫描 → `109` 积累前向收益 → `143` 纸面结算（+ `159` 新币账户 D）

- 价格活源：`config/data_paths.yaml` → `binance_free_db`（**无 emoji** 的 `Desktop\加密\`）
- Coinglass 加密 raw：冷库（klines 停 2026-07-07）；宏观仍活
- 108 冷却：YAML `cooldown_hours` 对 `forward_replay_returns.csv` 生效
- 109 日报 = **积累全书**（不只当天 1 笔）
- s001 法庭 = **`wash_cvd` 子集**；`cvd_bear` 是弱定义对照
- `C_path72` **只吃 wash_cvd**
- 账户 D 回填 ≠ 前向
- 日看板：`reports/dashboard/index.html`（174，静态页；主图不含 D 回填）
- E26 选前窗（2026-08-25 → 2026-11-03 UTC）：A/B 的 wash_cvd **新开仓 size×0.5**（Owner 2026-08-28 执行草案）；C/C_path72/D 与已持仓不动
- 108 扫描池 = universe − benchmarks − `disabled_pull_symbols`（股票/商品代币只靠 218 周同步，不进小时扫描）

## 不要碰

- `paper_plan_engine` / ResearchJob / `01–08` / `agent_tasks` 里 7 月 ARC：不是现行纸面
- 复活 s005 / s018；密铺 funding；Unlock 扩历（Owner A）
- 改 A 账户 27bps 成本锚
- 行情进 git；新数据库中间件

## 现行阅读

`PROJECT_CONSTITUTION.md` · `GRAVEYARD.md` · `EDGE_LEDGER.md` · `QUANT_METHODOLOGY.md`

7 月交接 / Playbook / `OWNER_DECISIONS_NEEDED` 大量过时（仍写 CoinGlass→Binance PARK）。冲突以本文件 + 代码为准。
