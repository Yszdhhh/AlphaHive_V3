# 227 几何 + 拥挤度 + 池子卫生 S0

- date: 2026-08-12 11:16 UTC
- events: 4127 from `lab_multi_s0_225_events.csv`
- isolated−crowded mean Δ r168 = 3.89% CI[2.29,5.51]
- **exploratory；不宣布 GO**

## 结果

- **S0_WEAK_POS** · base_all_r168: n=4127 mean=1.99% med=-0.30% CI[1.26,2.71] pos=49% net27=1.45%
- **S0_INTERESTING** · base_conf4_r168: n=2280 mean=4.36% med=1.34% CI[3.29,5.58] pos=55% net27=3.82%
- **S0_INTERESTING** · T2_slow_path_r168: n=2951 mean=2.55% med=0.15% CI[1.62,3.50] pos=51% net27=2.01%
- **UNDERPOWERED** · T2_fast_v_r168: empty
- **S0_INTERESTING** · T2_slow_x_conf4_r168: n=1626 mean=4.81% med=1.73% CI[3.48,6.10] pos=56% net27=4.27%
- **UNDERPOWERED** · T2_fast_x_conf4_r168: empty
- **S0_INTERESTING** · T2_conf4_pe_low_eff_choppy_r168: n=760 mean=7.97% med=2.23% CI[5.45,10.89] pos=58% net27=7.43%
- **S0_INTERESTING** · T2_conf4_pe_mid_r168: n=760 mean=3.64% med=1.33% CI[2.12,5.29] pos=54% net27=3.10%
- **S0_INTERESTING** · T2_conf4_pe_high_eff_straight_r168: n=760 mean=1.48% med=0.65% CI[0.54,2.63] pos=52% net27=0.94%
- **S0_INTERESTING** · T3_isolated_r168: n=1981 mean=3.73% med=0.00% CI[2.49,5.18] pos=50% net27=3.19%
- **S0_WEAK_OR_NEG** · T3_crowded_r168: n=1157 mean=-0.16% med=-0.99% CI[-1.10,0.79] pos=46% net27=-0.70%
- **S0_INTERESTING** · T3_isolated_x_conf4_r168: n=1148 mean=5.79% med=1.41% CI[3.87,7.92] pos=54% net27=5.25%
- **S0_INTERESTING** · T3_crowded_x_conf4_r168: n=577 mean=2.16% med=0.07% CI[0.85,3.65] pos=50% net27=1.62%
- **S0_WEAK_POS** · T5_pure_alt_r168: n=4015 mean=2.03% med=-0.31% CI[1.28,2.88] pos=49% net27=1.49%
- **S0_WEAK_POS** · T5_stockish_r168: n=112 mean=0.33% med=0.34% CI[-1.29,2.02] pos=52% net27=-0.21%
- **S0_INTERESTING** · T5_pure_alt_conf4_r168: n=2223 mean=4.43% med=1.37% CI[3.29,5.69] pos=54% net27=3.89%
- **S0_INTERESTING** · conf4_pre2025: n=1316 mean=5.03% med=2.72% CI[3.85,6.48] pos=60% net27=4.49%
- **S0_WEAK_POS** · conf4_post2025: n=964 mean=3.45% med=-0.70% CI[1.54,5.60] pos=48% net27=2.91%
- **S0_INTERESTING** · slow_conf4_pre: n=966 mean=6.06% med=3.30% CI[4.42,7.64] pos=62% net27=5.52%
- **S0_WEAK_POS** · slow_conf4_post: n=660 mean=2.98% med=-0.47% CI[0.68,5.13] pos=48% net27=2.44%

## Lead 粗读

- S0_INTERESTING · base_conf4_r168: n=2280 mean=4.36% med=1.34% CI[3.29,5.58] pos=55% net27=3.82%
- S0_INTERESTING · T2_slow_x_conf4_r168: n=1626 mean=4.81% med=1.73% CI[3.48,6.10] pos=56% net27=4.27%
- UNDERPOWERED · T2_fast_x_conf4_r168: empty
- S0_INTERESTING · T3_isolated_x_conf4_r168: n=1148 mean=5.79% med=1.41% CI[3.87,7.92] pos=54% net27=5.25%
- S0_INTERESTING · T3_crowded_x_conf4_r168: n=577 mean=2.16% med=0.07% CI[0.85,3.65] pos=50% net27=1.62%
- S0_INTERESTING · T5_pure_alt_conf4_r168: n=2223 mean=4.43% med=1.37% CI[3.29,5.69] pos=54% net27=3.89%
- S0_INTERESTING · conf4_pre2025: n=1316 mean=5.03% med=2.72% CI[3.85,6.48] pos=60% net27=4.49%
- S0_WEAK_POS · conf4_post2025: n=964 mean=3.45% med=-0.70% CI[1.54,5.60] pos=48% net27=2.91%

## 重大/可跟进标记

- **T3 拥挤度**：孤立 − 拥挤 CI 下界 >0 → 环境门控候选
- **T2 慢路径×conf4**：S0_INTERESTING → 可进形态 holdout 候选
- **T3 孤立×conf4** 强于拥挤 → 与 cascade 叙事一致

明细：`G:\Quant test\AlphaHive_V3\reports\lab_geometry_crowd_227_events.csv`
