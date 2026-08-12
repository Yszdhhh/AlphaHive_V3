# 实验室会话纪要 2026-08-12（并行推进）

> exploratory only。前向影子仍是法庭。重大发现如下；细表见各子报告。

## 避雷已遵守

- 不复活：funding 方向、s018 CS_MN、单特征极值、净流入、CVD slope 换皮  
- s014 稀疏 carry 已测 → **WEAK**（fund+ / cost− / price−）

## 重大发现（按可操作性）

### 1. 主线在 binance 全历史上 **4h 确认仍然立得住**（225）

| 切片 | n | mean r168 | med | CI | 标签 |
|---|---:|---:|---:|---|---|
| 全 wash | 4127 | +1.99% | −0.30% | [+1.26,+2.71] | mean 正但 med 负 |
| **conf4h** | 2280 | **+4.36%** | **+1.34%** | **[+3.29,+5.58]** | **S0_INTERESTING** |
| CVD settle + conf4 | 590 | +5.58% | +1.09% | [+3.53,+8.38] | S0_INTERESTING |
| 低流动性层 | 1376 | +3.34% | +0.63% | [+2.07,+4.70] | S0_INTERESTING |
| 2025+ episode | 1860 | +0.76% | **−1.95%** | 跨 0 边缘 | **前向应保守** |

**含义：** 新库复测支持「wash + 4h 确认」作为主规格；裸 wash 中位数不稳。2025 后中位数转负 → 影子判决勿过度乐观。

### 2. **事件拥挤度门控**（227）— 新的环境层候选

- 孤立（±2h ≤2 事件）− 拥挤（≥5）：**Δ r168 = +3.89% CI[+2.29,+5.51]**  
- 孤立×conf4：n=1148 mean **+5.79%** med +1.41%  
- 拥挤×conf4：n=577 mean +2.16% med ~0  

**含义：** 可做 annotate「回避级联小时」——**不增交易频率**，只减仓/跳过。建议下一刀：写进 108 旁路标注（Owner 签批后）。

### 3. 路径几何（227）— 有信号但命名要小心

- conf4 内 **path_eff 低（曲折吸筹）** 档 mean **+7.97%** CI[+5.45,+10.89]  
- path_eff 高（直线插针）档 mean +1.48%  
- 「慢路径×conf4」n=1626 mean +4.81% CI+  

**含义：** 更像「充分换手的洗盘」优于「单针 V」；**须 S1 holdout 冻结形态**，禁止事后改定义。

### 4. 恢复速度 / 12h MFE（229）— **有条件兴趣 + 前视警告**

- conf4 上 **12h MFE 顶三分位**：r168 **+11.5%**，相对 conf4 uplift **+7.1pp**，控 r4 后 residual uplift 仍 **+4.1pp**  
- hours_to_+2%：**控 r4 后失败**（几乎是 4h 收益重述）  

**Lead 审计：** 若入场在 **T+4h 确认时点**，则 **12h MFE 含确认后 8h 未来 → 不可直接作实时仓位**。  
可执行改写：**仅用确认时点已实现的 0–4h MFE/路径** 再测；未过线前 **不接线**。

### 5. s014 稀疏收租（226）— 关闭主推进

- fund 约 +13bps / 回合，**小于 16–27bps RT**  
- 价格腿更负 → 与墓地「gross 真、成本+价格杀死」一致  
- **默认不进 S1**

### 6. s009 池子卫生（228）

- candidates 几乎全是 pure alt（stockish ~2%）  
- D 纸面 stockish 样本极少；**结构污染不是当前主矛盾**  
- 仍建议规则层显式 exclude stock/commodity 代币

## 建议队列（继续）→ 2026-08-12 已执行

| 序 | 动作 | 结果 |
|---|---|---|
| 1 | 拥挤度 annotate | **108 + yaml `crowd_gate` 已接线**（annotate-only） |
| 2 | path_eff S1 holdout | **S1_PASS + PAPER_CANDIDATE** → 见 `PAPER_CANDIDATE_PATH_EFF.md` |
| 3 | 可执行 4h MFE | S0 有边但 residual vs r4 **未过** → 非 paper |
| 4 | 前向影子 | 继续 |
| 5 | s014 | WEAK 休眠 |

## 纸面通知

- **需要 Owner 拍板：** `PATH_EFF_LOW`（E33）是否进 143  
- 其余：**无新 PAPER_READY**（mfe4h 未过 residual；拥挤度仅 annotate）

## 产物索引

| 报告 | 路径 |
|---|---|
| 多线 S0 | `reports/lab_multi_s0_225.md` |
| 几何+拥挤 | `reports/lab_geometry_crowd_227.md` |
| s014 稀疏 | `reports/s014_sparse_s0.md` |
| 恢复速度 | `reports/recovery_speed_s0_229.md` |
| 菜单 | `reports/lab_research_menu_20260812.md` |
| 池子卫生 | `reports/s009_pool_hygiene_228.md` |
