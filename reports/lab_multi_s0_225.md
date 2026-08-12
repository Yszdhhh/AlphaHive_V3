# 225 实验室多线 S0（binance 全历史）

- date: 2026-08-12 11:06 UTC
- symbols: 40 · wash events: 4127 · fund events: 5616
- **exploratory / development；不宣布 GO / historical_pass**
- 避雷：funding 方向族 / s018 CS_MN / 单特征极值 / 净流入

## 结果

- **S0_WEAK_OR_NEG** · A_wash_all_r168: n=4127 mean=1.99% med=-0.30% CI[1.26,2.71] pos=49% net27=1.45% net16=1.66%
- **S0_INTERESTING** · A_wash_all_r24: n=4126 mean=0.52% med=0.54% CI[0.23,0.81] pos=54% net27=-0.02% net16=0.20%
- **S0_WEAK_OR_NEG** · B_settle_cvd_r168: n=1007 mean=4.16% med=-0.31% CI[2.39,6.10] pos=49% net27=3.62% net16=3.84%
- **S0_INTERESTING** · B_conf4h_r168: n=2280 mean=4.36% med=1.34% CI[3.29,5.55] pos=55% net27=3.82% net16=4.04%
- **S0_INTERESTING** · B_cvd_and_conf4_r168: n=590 mean=5.58% med=1.09% CI[3.53,8.38] pos=53% net27=5.04% net16=5.25%
- **S0_INTERESTING** · B_vol15_r168: n=1269 mean=4.93% med=0.37% CI[3.26,6.82] pos=51% net27=4.39% net16=4.61%
- **S0_INTERESTING** · C_liq_low_r168: n=1376 mean=3.34% med=0.63% CI[2.07,4.70] pos=52% net27=2.80% net16=3.02%
- **S0_WEAK_OR_NEG** · C_liq_mid_r168: n=1375 mean=1.72% med=-0.22% CI[0.69,2.92] pos=49% net27=1.18% net16=1.40%
- **S0_WEAK_OR_NEG** · C_liq_high_r168: n=1376 mean=0.90% med=-1.61% CI[-0.62,2.54] pos=46% net27=0.36% net16=0.58%
- **S0_WEAK_OR_NEG** · D_ep_2022_r168: n=429 mean=-0.37% med=0.36% CI[-1.60,0.95] pos=52% net27=-0.91% net16=-0.70%
- **S0_INTERESTING** · D_ep_2023_r168: n=587 mean=3.71% med=1.37% CI[2.26,5.31] pos=56% net27=3.17% net16=3.38%
- **S0_WEAK_OR_NEG** · D_ep_2024_r168: n=472 mean=2.29% med=-0.39% CI[0.50,4.30] pos=49% net27=1.75% net16=1.97%
- **S0_WEAK_OR_NEG** · D_ep_2025p_r168: n=1860 mean=0.76% med=-1.95% CI[-0.57,2.16] pos=43% net27=0.22% net16=0.43%
- **S0_WEAK_OR_NEG** · F_rel_under_btc_r168: n=2281 mean=2.90% med=-1.09% CI[1.73,4.15] pos=47% net27=2.36% net16=2.58%
- **S0_WEAK_POS** · E_sparse_fund_short_gross: n=5616 mean=0.03% med=0.11% CI[-0.17,0.25] pos=52% net27=-0.51% net16=-0.29%
- **S0_WEAK_OR_NEG** · E_sparse_fund_only: n=5616 mean=-0.06% med=-0.01% CI[-0.06,-0.05] pos=50% net27=-0.60% net16=-0.38%
- **S0_WEAK_POS** · E_sparse_price_only: n=5616 mean=0.09% med=0.12% CI[-0.12,0.32] pos=52% net27=-0.45% net16=-0.23%
- **S0_WEAK_OR_NEG** · E_sparse_net27: n=5616 mean=-0.51% med=-0.43% CI[-0.71,-0.29] pos=43% net27=-1.05% net16=-0.83%

## Lead 粗读

- 主线 wash 全样本 r168: n=4127 mean=1.99% CI=[1.26,2.71] → S0_WEAK_OR_NEG
- CVD settle + 4h confirm: n=590 mean=5.58% → S0_INTERESTING
- 稀疏 funding 空 1 期 net27: n=5616 mean=-0.51% → S0_WEAK_OR_NEG

## 下一步
- S0_INTERESTING 才考虑写 alpha_card / 进 S1
- UNDERPOWERED 扩样本或关
- 前向影子仍是最终法庭
