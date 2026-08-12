# 233 path_eff 账户层补测

- date: 2026-08-12 14:59 UTC
- conf4 n=2280 · path_eff≤q33 n=760 (q33=0.3189)
- 入场：4h 确认后下一 open；成本单边 27.0bps×2
- 名义 $1000/事件；Sharpe=日收益年化（√365）

## BASE_CONF4

- C_CONFIRM_163: n=2280 ann_trades=352.4/yr mean_pnl=$14.2 med=$-8.9 win=46% total=$32424 Sharpe=1.11 MDD=-25.6% max_concurrent=38 mean_hold=163h years=6.47
- TIME_24: n=2280 ann_trades=351.5/yr mean_pnl=$0.7 med=$-2.8 win=47% total=$1572 Sharpe=0.22 MDD=-56.6% max_concurrent=14 mean_hold=24h years=6.49
- TIME_72: n=2280 ann_trades=351.8/yr mean_pnl=$8.7 med=$-4.1 win=48% total=$19909 Sharpe=0.89 MDD=-25.0% max_concurrent=21 mean_hold=72h years=6.48
- TIME_168: n=2280 ann_trades=352.4/yr mean_pnl=$15.1 med=$-10.7 win=46% total=$34532 Sharpe=1.15 MDD=-27.4% max_concurrent=38 mean_hold=168h years=6.47
- STOP_20_MAX168: n=2280 ann_trades=352.1/yr mean_pnl=$6.8 med=$-17.7 win=44% total=$15525 Sharpe=0.66 MDD=-43.4% max_concurrent=36 mean_hold=149h years=6.48
- STOP_20_TRAIL50: n=2280 ann_trades=352.1/yr mean_pnl=$7.0 med=$-17.5 win=44% total=$15941 Sharpe=0.63 MDD=-43.1% max_concurrent=36 mean_hold=149h years=6.48

## PATH_EFF_LOW

- C_CONFIRM_163: n=760 ann_trades=117.5/yr mean_pnl=$41.4 med=$-5.0 win=48% total=$31483 Sharpe=1.26 MDD=-22.2% max_concurrent=18 mean_hold=162h years=6.47
- TIME_24: n=760 ann_trades=117.2/yr mean_pnl=$10.3 med=$-1.8 win=49% total=$7837 Sharpe=0.91 MDD=-13.9% max_concurrent=9 mean_hold=24h years=6.48
- TIME_72: n=760 ann_trades=117.3/yr mean_pnl=$27.4 med=$1.3 win=51% total=$20828 Sharpe=1.21 MDD=-14.7% max_concurrent=11 mean_hold=72h years=6.48
- TIME_168: n=760 ann_trades=117.5/yr mean_pnl=$43.0 med=$-7.2 win=47% total=$32691 Sharpe=1.24 MDD=-20.7% max_concurrent=18 mean_hold=167h years=6.47
- STOP_20_MAX168: n=760 ann_trades=117.5/yr mean_pnl=$31.1 med=$-14.5 win=44% total=$23603 Sharpe=0.99 MDD=-20.9% max_concurrent=16 mean_hold=145h years=6.47
- STOP_20_TRAIL50: n=760 ann_trades=117.5/yr mean_pnl=$27.7 med=$-14.1 win=45% total=$21090 Sharpe=0.94 MDD=-20.9% max_concurrent=16 mean_hold=145h years=6.47

## 对照表（PATH_EFF_LOW vs BASE）

```
        book            mode   sharpe       mdd    total_pnl  mean_pnl    med_pnl      win    n    years  ann_trades  max_concurrent  mean_hold_h
  BASE_CONF4   C_CONFIRM_163 1.110251 -0.256108 32424.252845 14.221164  -8.876493 0.464474 2280 6.469541  352.420652              38   162.736404
  BASE_CONF4         TIME_24 0.216482 -0.565641  1572.325374  0.689616  -2.846570 0.470614 2280 6.485969  351.528071              14    23.991228
  BASE_CONF4         TIME_72 0.894993 -0.249646 19909.243748  8.732124  -4.098934 0.478070 2280 6.480493  351.825095              21    71.957018
  BASE_CONF4        TIME_168 1.149570 -0.273973 34532.159471 15.145684 -10.650777 0.459211 2280 6.469541  352.420652              38   167.721053
  BASE_CONF4  STOP_20_MAX168 0.664356 -0.433658 15524.606526  6.809038 -17.652951 0.436404 2280 6.475017  352.122622              36   149.419737
  BASE_CONF4 STOP_20_TRAIL50 0.629255 -0.431263 15940.902428  6.991624 -17.474557 0.437281 2280 6.475017  352.122622              36   149.198684
PATH_EFF_LOW   C_CONFIRM_163 1.260519 -0.222078 31482.603216 41.424478  -5.008031 0.480263  760 6.466804  117.523285              18   162.215789
PATH_EFF_LOW         TIME_24 0.906018 -0.139257  7837.249351 10.312170  -1.846826 0.486842  760 6.483231  117.225507               9    23.973684
PATH_EFF_LOW         TIME_72 1.208169 -0.147452 20827.686570 27.404851   1.293544 0.505263  760 6.477755  117.324598              11    71.871053
PATH_EFF_LOW        TIME_168 1.241797 -0.206672 32691.391638 43.014989  -7.244410 0.473684  760 6.466804  117.523285              18   167.176316
PATH_EFF_LOW  STOP_20_MAX168 0.985234 -0.209485 23602.920929 31.056475 -14.473782 0.444737  760 6.466804  117.523285              16   145.348684
PATH_EFF_LOW STOP_20_TRAIL50 0.941602 -0.209485 21089.884033 27.749847 -14.122704 0.447368  760 6.466804  117.523285              16   144.885526
```

## 退出原因占比（PATH_EFF_LOW）

### STOP_20_MAX168
```
reason
MAX_HOLD    0.761842
STOP        0.238158
```

### STOP_20_TRAIL50
```
reason
MAX_HOLD    0.753947
STOP        0.236842
TRAIL       0.009211
```

### C_CONFIRM_163
```
reason
C_CONFIRM_163    1.0
```

## Lead 结论

### 账户 C 口径（4h 确认入场 + ~163h 时间出）

| 指标 | BASE conf4 | PATH_EFF_LOW | 变化 |
|---|---:|---:|---|
| n / 年化频次 | 2280 / **352 笔/年** | 760 / **118 笔/年** | 频次约 **1/3** |
| 单笔 mean / med | +$14.2 / **−$8.9** | +$41.4 / **−$5.0** | mean 大升，med 仍略负 |
| 胜率 | 46% | 48% | 微升 |
| **Sharpe（日√365）** | **1.11** | **1.26** | **+0.15** |
| MDD | −25.6% | −22.2% | 略好 |
| 最大并发 | 38 | 18 | 占用更低 |

### 退出网格（仅 PATH_EFF_LOW）

| 退出 | Sharpe | med $/笔 | MDD | 解读 |
|---|---:|---:|---:|---|
| TIME_24 | 0.91 | −1.8 | −13.9% | 太短，edge 吃不完 |
| **TIME_72** | **1.21** | **+$1.3** | **−14.7%** | **med 转正，风险最好档之一** |
| TIME_168 / C_163 | ~1.24–1.26 | −5~−7 | −21~−22% | mean/Sharpe 略高，med 仍负（尾部） |
| STOP−20% / +trail | ~0.94–0.99 | −14 | −21% | **止损拖累**（约 24% 笔触 STOP），与 180 一致 |

### 总判

1. **频次**：path_eff 过滤后约 **120 笔/年**（历史 ~6.5y 口径），个人可执行；并发峰值约 **18**（$1k/笔理论峰值占用 ~$18k，实际应再加冷却/资金上限）。
2. **夏普**：C 口径 **1.26 > 基线 1.11**，有改善但不是数量级跃迁。
3. **退出**：**默认 168h 不是唯一最优**；**72h 时间出** med 转正、MDD 更浅，更适合「少吃尾部」。**−20% 止损不推荐** 作为主退出。
4. **中位数问题未消失**：长持有 med 仍负 → 账户曲线靠右尾；纸面必须盯 med/分位，不能只看 mean/Sharpe。
5. **仍非 live**；若进 143，建议：`path_eff_low + conf4 入场 + 优先 TIME_72（或 C_163 对照）+ 不做紧止损`。

明细：`path_eff_account_layer_233_trades.csv`  
权益（C_163 path_eff）：`path_eff_account_layer_233_equity.csv`
