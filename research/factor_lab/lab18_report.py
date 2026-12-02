import pandas as pd, numpy as np, os, warnings
warnings.filterwarnings("ignore")
OUT=r"G:\Quant test\AlphaHive_V3\research\factor_lab"
wf=pd.read_csv(os.path.join(OUT,"walkforward_three_layer.csv"),index_col=0,parse_dates=True)
x=wf["comb"]; eq=(1+x).cumprod()
print(f"走查(2022-01→2026-11, 半年重估, 杠杆上限3x, 目标波动 L1 10%/L2 15%/L3 12%)")
print(f"  组合: SR={x.mean()/x.std()*np.sqrt(365):+.2f} 累计={eq.iloc[-1]-1:+.1%} MDD={(eq/eq.cummax()-1).min():.1%} 年化波动={x.std()*np.sqrt(365):.1%} CAGR={(eq.iloc[-1])**(365/len(x))-1:+.1%}")
print("  逐年:",(x.groupby(x.index.year).apply(lambda s:(1+s).prod()-1)*100).round(1).to_dict())
print("  分层SR:",{k:round(float(wf[k].mean()/wf[k].std()*np.sqrt(365)),2) for k in ["L1","L2","L3"]})
print("  最大单日回撤:",round(float(x.min())*100,1),"% 于",x.idxmin().date())
# 风险预算敏感性
for wl3 in [0.4,0.5,0.6,0.7]:
    rest=1-wl3; c=wl3*wf["L3"]+rest/2*wf["L2"]+rest/2*wf["L1"]
    e=(1+c).cumprod(); print(f"  L3 权重 {wl3:.0%}: SR={c.mean()/c.std()*np.sqrt(365):+.2f} 累计={e.iloc[-1]-1:+.0%} MDD={(e/e.cummax()-1).min():.1%} 波动={c.std()*np.sqrt(365):.1%}")
