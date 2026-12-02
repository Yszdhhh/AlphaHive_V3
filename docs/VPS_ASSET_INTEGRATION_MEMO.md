# AlphaHive V3 与 VPS 云端资产整合备忘录 (Memo)

**记录时间**：2026-09-05  
**归档位置**：`G:\Quant test\vps_backup_20260905\`  
**关联项目**：`G:\Quant test\AlphaHive_V3`（真理源）  
**远程节点**：RackNerd VPS (`172.245.52.129:50022`，Ubuntu 24.04，Docker 29.4，Python 3.12，免密 SSH: `ssh racknerd`)

---

## 一、云端下载资产清单 (Asset Inventory)

本批资产从云端海外节点完整提取并归档至 `G:\Quant test\vps_backup_20260905\`，共 6 项核心文件：

| 文件名 | 大小 | 原始路径 | 核心数据与内容 |
| :--- | :---: | :--- | :--- |
| **`alpha_live_export_20260519T054744Z.tar.gz`** | 402 KB | `~/alpha_live_export_...` | **2026年5月实盘/影子盘完整执行镜像**。解包含：<br>• `fills.csv` (200笔真实撮合成交，含 actual_price, fee_rate, recorded_fee)<br>• `signal_log.csv` (1,217条原始信号)<br>• `candidates/mirror_signal_log.csv` (151条)<br>• `orders.csv`, `positions.csv`, `trades.csv`, `balances.csv` |
| **`sentry.db.gz`** | 2.7 MB (解压190MB) | `~/crypto-sentry/data/sentry.db` | **主流币高频微观结构数据库**。包含 BTC/ETH/BNB 连续数月的前 20 档盘口名义深度（Notional Depth）与 24h 已实现波动率抽样 |
| **`crypto_sentry_config.yaml`** | 638 B | `~/crypto-sentry/config.yaml` | 盘口监控配置与 20 档深度计算口径参数 |
| **`pepe_raw.csv`** | 1.15 MB | `~/pepe_raw.csv` | 2026-05-25 币安直连撮合高频 PEPE 行情原始数据 |
| **`cheems_raw.csv`** | 1.15 MB | `~/cheems_raw.csv` | 2026-05-25 币安直连撮合高频 CHEEMS 行情原始数据 |
| **`vps_binance_ingester.py`** | 14.7 KB | `~/vps_binance_ingester.py` | 海外端币安高速数据抓取与对齐脚本 |
| **`alpha_live_export_runner.py`** | 22.7 KB | `~/alpha_live_export_runner.py` | 自动化执行导出与校验器 |

---

## 二、与 AlphaHive V3 研发的整合价值与后续研究规划

### 1. 账户 D 执行层成本模型校准 (Execution Cost Calibration)
* **背景**：2026-09-03 盘后报告 (`reports/execution_phase1_D_report.md`) 显示账户 D (`nl_washout` 新币突破) 名义收益 +55.6%，但 76% 交易触碰参与率 >0.1% 红线，中位滑点高达 131 bps（此前模型假设仅 27 bps）。
* **整合动作**：利用 `fills.csv` 中 200 笔新币/次新币（含 DEEP, SAGA, NIL, CHIP, BLUAI 等）在海外节点直接撮合的真实成交价与名义价差，拟合**真实冲击成本非线性函数**：$Cost = f(ParticipationRate, Volatility)$，将纸面虚高收益校准为可实盘落地的真实超额。

### 2. 9月18日 前向独立判决窗口 (E01 wash_cvd OOS 验证)
* **背景**：唯一核心 Edge E01 即将在 2026-09-18 迎来前向样本裁决。
* **整合动作**：`signal_log.csv` 封存的 1,217 条记录是在海外 VPS 端独立生成的绝对样本外数据（Out-Of-Sample），可用于无偏检验 `wash_cvd` 在不同历史波动率区制下的信号半衰期。

### 3. 微观订单簿深度过滤器 (Orderbook Depth Filter)
* **背景**：AlphaHive V3 目前以 1h K 线和持仓量 OI 为主，缺少 L2 盘口厚度特征。
* **整合动作**：解析 `sentry.db` 中的 20 档盘口名义深度时序，研发**入场盘口流动性闸门**，在流动性枯竭阶段禁止触发大单，防止插针反噬。

### 4. 海外低延迟执行节点定位 (Distributed Execution Worker)
* **架构演进**：
  * **本地 G 盘 (AlphaHive V3)**：负责策略研发、因子挖掘、重度回测、风控台账（大脑）；
  * **海外 VPS (`racknerd:50022`)**：已具备 Docker 29.4、Python 3.12 及本地免密 SSH。未来进入 Phase 2 实盘时，作为低延迟无代理直连币安撮合接口的分布式执行轻节点（Worker）。
