import pandas as pd, numpy as np, os, warnings
warnings.filterwarnings("ignore")
OUT=r"G:\Quant test\tmp\factor_lab"
S=pd.read_pickle(os.path.join(OUT,"lab_state.pkl")); F,elig,idx,close=S["F"],S["elig"],S["idx"],S["close"]
r1=close.pct_change().where(elig); mr=r1.clip(-0.5,0.5).mean(axis=1)
m7=(1+mr).rolling(7).apply(np.prod,raw=True)-1
uni=(1+mr.fillna(0)).cumprod()
print("== 7日跌幅分档 → 未来1/3/7/14天 山寨等权(多头)收益，无前视 ==")
for lo,hi in [(-1.0,-0.25),(-0.25,-0.15),(-0.15,-0.08),(-0.08,0.0),(0.0,0.08),(0.08,0.15),(0.15,0.25),(0.25,1.0)]:
    m=(m7>=lo)&(m7<hi)
    out=[]
    for h in [1,3,7,14]:
        fr=(uni.shift(-h)/uni-1)[m].dropna()
        out.append(f"{h}d {fr.mean()*100:+.2f}%(胜{(fr>0).mean()*100:.0f}%)")
    print(f"  7d跌幅 [{lo*100:+.0f}%,{hi*100:+.0f}%): n={m.sum():4d} | "+" ".join(out))
print("\n== 21日跌幅分档 → 未来14天 ==")
m21=(1+mr).rolling(21).apply(np.prod,raw=True)-1
for lo,hi in [(-1.0,-0.35),(-0.35,-0.25),(-0.25,-0.15),(-0.15,-0.05),(-0.05,0.05),(0.05,0.15),(0.15,0.3),(0.3,1.0)]:
    m=(m21>=lo)&(m21<hi); fr=(uni.shift(-14)/uni-1)[m].dropna()
    print(f"  21d跌幅 [{lo*100:+.0f}%,{hi*100:+.0f}%): n={m.sum():4d} 14d均值={fr.mean()*100:+.2f}% 中位={fr.median()*100:+.2f}% 胜率={(fr>0).mean()*100:.0f}%")
