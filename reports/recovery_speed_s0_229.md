# 229 Recovery-speed score S0 (E18 conf4 subset)

- date: 2026-08-12 11:18 UTC
- source: `lab_multi_s0_225_events.csv` · conf4 n=2280 / all=4127
- features: (a) hours_to_+2% after event · (b) 12h MFE · form=rank terciles
- target: r168 · cost note: 27bps RT · price path only (not cvd_slope)
- coverage: hours_to_plus2=100% hit_plus2=96% mfe_12h=100%
- **exploratory / verdict only；不宣布 GO / historical_pass**

## VERDICT: **S0_PASS**

## Pre-register gates

- Pass: T3 mean r168 CI_lo>0 **and** uplift vs all conf4 ≥0.75pp with uplift CI_lo>0
- Fail: effect vanishes after OLS residual of r168 on r4

## Form verdicts

### hours_to_plus2 → **S0_FAIL_R4_CONTROL**

- hours_to_plus2_T3: n=760 mean=7.60% med=3.40% CI[5.32,10.22] pos=57% net27=7.33%
- hours_to_plus2_all_conf4: n=2280 mean=4.36% med=1.34% CI[3.29,5.55] pos=55% net27=4.09%
- uplift T3−all: 3.23% CI[0.71,5.81] (need ≥0.75pp & CI_lo>0)
- residual (r168~r4) T3 mean: 0.85% CI[-1.55,3.51]
- residual uplift T3−all: 0.85% CI[-1.74,3.47] survives=False

### mfe_12h → **S0_PASS**

- mfe_12h_T3: n=760 mean=11.49% med=5.98% CI[8.81,14.82] pos=65% net27=11.22%
- mfe_12h_all_conf4: n=2280 mean=4.36% med=1.34% CI[3.29,5.55] pos=55% net27=4.09%
- uplift T3−all: 7.13% CI[4.41,10.17] (need ≥0.75pp & CI_lo>0)
- residual (r168~r4) T3 mean: 4.11% CI[1.43,7.21]
- residual uplift T3−all: 4.11% CI[1.25,7.03] survives=True

## Full packs

- all_conf4_r168: n=2280 mean=4.36% med=1.34% CI[3.29,5.55] pos=55% net27=4.09%
- all_conf4_r168_resid_r4: n=2280 mean=-0.00% med=-2.34% CI[-1.04,1.17] pos=42% net27=-0.27%
- hours_to_plus2_T1_r168: n=760 mean=1.15% med=0.10% CI[0.20,2.26] pos=50% net27=0.88%
- hours_to_plus2_T1_resid: n=760 mean=-0.88% med=-1.91% CI[-1.80,0.24] pos=40% net27=-1.15%
- hours_to_plus2_T2_r168: n=760 mean=4.35% med=1.80% CI[2.59,6.37] pos=56% net27=4.08%
- hours_to_plus2_T2_resid: n=760 mean=0.03% med=-2.55% CI[-1.72,2.06] pos=42% net27=-0.24%
- hours_to_plus2_T3_r168: n=760 mean=7.60% med=3.40% CI[5.32,10.22] pos=57% net27=7.33%
- hours_to_plus2_T3_resid: n=760 mean=0.85% med=-2.70% CI[-1.55,3.51] pos=44% net27=0.58%
- mfe_12h_T1_r168: n=760 mean=-1.10% med=-1.13% CI[-2.06,-0.08] pos=45% net27=-1.37%
- mfe_12h_T1_resid: n=760 mean=-3.32% med=-3.04% CI[-4.26,-2.30] pos=35% net27=-3.59%
- mfe_12h_T2_r168: n=760 mean=2.70% med=1.36% CI[1.46,4.12] pos=54% net27=2.43%
- mfe_12h_T2_resid: n=760 mean=-0.79% med=-2.40% CI[-2.06,0.62] pos=43% net27=-1.06%
- mfe_12h_T3_r168: n=760 mean=11.49% med=5.98% CI[8.81,14.82] pos=65% net27=11.22%
- mfe_12h_T3_resid: n=760 mean=4.11% med=-0.46% CI[1.43,7.21] pos=49% net27=3.84%

## Descriptive IC (Spearman)

- speed(−hours) vs r168: 0.121 · vs r4: 0.636 · vs resid: 0.009
- mfe_12h vs r168: 0.230 · vs r4: 0.687 · vs resid: 0.093

## Lead read

- **hours_to_plus2**: S0_FAIL_R4_CONTROL · T3 mean=7.60% uplift=3.23pp resid_uplift=0.85pp
- **mfe_12h**: S0_PASS · T3 mean=11.49% uplift=7.13pp resid_uplift=4.11pp

- **Overall: S0_PASS** — size/rank layer candidate only if S0_PASS; no wiring / no GO claim from this script.

明细：`recovery_speed_s0_229_events.csv`
