# s014 SPARSE funding harvest — S0 exploratory

- date: 2026-08-12 11:11 UTC
- script: `scripts/226_s014_sparse_s0.py`
- funding: `C:\Users\10639\Desktop\加密\binance_free_db\history\funding` (68 alts, excl BTC/ETH)
- prices: `harness.lib.klines_store` auto (binance history preferred)
- semantics: `is_capped` excluded; unit decimal per settlement
- **≠ s018 CS_MN** · **≠ s005 direction** · exploratory · **no GO / no historical_pass**

## Pre-registered test (locked before run)

1. Universe: alts with funding parquet; exclude BTC/ETH
2. Filter `is_capped=True` out (not true pressure)
3. Signal: `rate > 0` and `|rate| >= p95` of that symbol history (short-to-earn only)
4. Hold: 1 settlement (~8h) **or** until rate sign flips (max 3 settlements) — primary = until_flip max3
5. Split funding PnL vs price PnL; costs **16.2bps** and **27bps** round-trip on open/close once per episode
6. Time split pre/post 2025-01
7. Report n episodes + concentration by symbol

### Execution semantics (no entry look-ahead)

- Observe rate at settlement `t` → if extreme positive, **enter short at next 1h open after t**
- Earn funding on **subsequent** settlements while short (not the signal print)
- Exit after last held settlement’s next open
- Unhedged short book (price risk fully visible). Ideal s014 MN ≈ fund_only − cost if basis≈0.
- Graveyard note: `funding_level` died on turnover; this test is **sparse** (few episodes) not continuous.

## Primary verdict: **WEAK**

Primary book: **until_flip_max3** (unhedged short + funding)

### Primary summary

- **WEAK** · `primary` n=2287 symbols=61 mean_hold=2.96
  - fund/price/gross mean: 13.31 / -41.75 / -28.44 bps
  - med_gross=38.81 bps · gross CI[-63.39, 3.94] · pos_gross=54.8%
  - net16.2=-44.64 bps · net27=-55.44 bps CI[-90.39, -23.06] · pos_net27=51.2%
  - sum fund/price/gross: 304.373% / -954.823% / -650.450%
  - top5 |gross| share=34.0% · top5 n-share=18.8% · HHI=0.039

### Ideal hedged (fund_only − RT cost)

- **WEAK** · `fund_only_ideal_hedged` n=2287 symbols=61 mean_hold=2.96
  - fund/price/gross mean: 13.31 / 0.00 / 13.31 bps
  - med_gross=10.59 bps · gross CI[12.81, 13.87] · pos_gross=100.0%
  - net16.2=-2.89 bps · net27=-13.69 bps CI[-14.19, -13.13] · pos_net27=7.3%
  - sum fund/price/gross: 304.373% / 0.000% / 304.373%
  - top5 |gross| share=23.4% · top5 n-share=18.8% · HHI=0.027

### Expanding p95 sensitivity (stricter causal thr)

- **WEAK** · `expanding_p95` n=3098 symbols=62 mean_hold=2.92
  - fund/price/gross mean: 9.52 / -33.78 / -24.26 bps
  - med_gross=24.59 bps · gross CI[-52.62, 2.49] · pos_gross=54.1%
  - net16.2=-40.46 bps · net27=-51.26 bps CI[-79.62, -24.51] · pos_net27=49.8%
  - sum fund/price/gross: 294.897% / -1046.491% / -751.594%
  - top5 |gross| share=42.2% · top5 n-share=33.4% · HHI=0.049

### Time split (primary unhedged)

- **WEAK** · `pre` n=1791 symbols=37 mean_hold=2.99
  - fund/price/gross mean: 12.22 / -24.62 / -12.39 bps
  - med_gross=55.11 bps · gross CI[-47.40, 19.79] · pos_gross=55.2%
  - net16.2=-28.59 bps · net27=-39.39 bps CI[-74.40, -7.21] · pos_net27=52.9%
  - sum fund/price/gross: 218.948% / -440.941% / -221.993%
  - top5 |gross| share=43.6% · top5 n-share=23.5% · HHI=0.057
- **WEAK** · `post` n=496 symbols=29 mean_hold=2.82
  - fund/price/gross mean: 17.22 / -103.61 / -86.38 bps
  - med_gross=4.47 bps · gross CI[-177.35, 8.09] · pos_gross=53.4%
  - net16.2=-102.58 bps · net27=-113.38 bps CI[-204.35, -18.91] · pos_net27=45.0%
  - sum fund/price/gross: 85.425% / -513.883% / -428.458%
  - top5 |gross| share=61.0% · top5 n-share=59.5% · HHI=0.103
- same-direction net27 pre/post: **True**

### Hold-mode comparison

- **WEAK** · `primary_until_flip_max3` n=2287 symbols=61 mean_hold=2.96
  - fund/price/gross mean: 13.31 / -41.75 / -28.44 bps
  - med_gross=38.81 bps · gross CI[-63.39, 3.94] · pos_gross=54.8%
  - net16.2=-44.64 bps · net27=-55.44 bps CI[-90.39, -23.06] · pos_net27=51.2%
  - sum fund/price/gross: 304.373% / -954.823% / -650.450%
  - top5 |gross| share=34.0% · top5 n-share=18.8% · HHI=0.039
- **WEAK** · `fixed1_8h` n=3662 symbols=61 mean_hold=1.00
  - fund/price/gross mean: 4.92 / -15.96 / -11.04 bps
  - med_gross=9.31 bps · gross CI[-27.90, 5.14] · pos_gross=53.0%
  - net16.2=-27.24 bps · net27=-38.04 bps CI[-54.90, -21.86] · pos_net27=46.9%
  - sum fund/price/gross: 180.239% / -584.561% / -404.322%
  - top5 |gross| share=34.0% · top5 n-share=19.1% · HHI=0.042
- **WEAK** · `until_flip_max3` n=2287 symbols=61 mean_hold=2.96
  - fund/price/gross mean: 13.31 / -41.75 / -28.44 bps
  - med_gross=38.81 bps · gross CI[-63.39, 3.94] · pos_gross=54.8%
  - net16.2=-44.64 bps · net27=-55.44 bps CI[-90.39, -23.06] · pos_net27=51.2%
  - sum fund/price/gross: 304.373% / -954.823% / -650.450%
  - top5 |gross| share=34.0% · top5 n-share=18.8% · HHI=0.039

### Concentration (primary)

Best sum_gross:
- LDOUSDT: sum_gross=94.159%
- LINKUSDT: sum_gross=86.096%
- WLDUSDT: sum_gross=73.459%
- UNIUSDT: sum_gross=46.231%
- FARTCOINUSDT: sum_gross=42.252%
- TIAUSDT: sum_gross=40.679%
- GRASSUSDT: sum_gross=32.338%
- ORDIUSDT: sum_gross=24.200%
Worst sum_gross:
- 1000PEPEUSDT: sum_gross=-164.259%
- ESPORTSUSDT: sum_gross=-156.968%
- WIFUSDT: sum_gross=-121.655%
- TRUMPUSDT: sum_gross=-74.050%
- ASTERUSDT: sum_gross=-65.149%
Most episodes:
- ORDIUSDT: n=106 (4.6%)
- XMRUSDT: n=82 (3.6%)
- WIFUSDT: n=82 (3.6%)
- 1000BONKUSDT: n=80 (3.5%)
- FARTCOINUSDT: n=79 (3.5%)
- DOGEUSDT: n=77 (3.4%)
- LINKUSDT: n=76 (3.3%)
- ONDOUSDT: n=75 (3.3%)

## Red lines / interpretation

- mean net27 ≤ 0 (unhedged, 27bps RT)
- price leg magnitude > funding and negative (s018-like eat-carry)
- even fund_only − 27bps RT ≤ 0 → sparse edge smaller than RT friction

## Verdict rules used

- `S0_INTERESTING`: n≥80, mean net27>0, bootstrap CI_lo(net27)>0, med gross≥0
- `WEAK`: positive gross or fund hint but costs/price leg kill net, or unstable
- `FAIL`: fund edge ≤0 and net≤0 with adequate n
- `UNDERPOWERED`: n<80
- **Does not claim GO or historical_pass**

## Artifacts

- trades: `G:\Quant test\AlphaHive_V3\reports\s014_sparse_s0_trades.csv`
- report: `G:\Quant test\AlphaHive_V3\reports\s014_sparse_s0.md`

## Next (only if INTERESTING)

- Do **not** promote to S1 without Owner; do **not** revive continuous funding_level
- If only fund_only looks good: need real spot–perp hedge residual study
- If WEAK/FAIL: keep in exploratory; do not modify s018/s005
