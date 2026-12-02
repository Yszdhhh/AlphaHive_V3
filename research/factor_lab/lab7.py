import pandas as pd, numpy as np, os, warnings, json
warnings.filterwarnings("ignore")
OUT=r"G:\Quant test\tmp\factor_lab"; ROOT=r"C:\Users\10639\Desktop\加密\binance_free_db"
S=pd.read_pickle(os.path.join(OUT,"lab_state.pkl"))
F,elig,idx,close=S["F"],S["elig"],S["idx"],S["close"]
FD={}
for s in close.columns:
    p=os.path.join(ROOT,"history","funding",s+".parquet")
    if os.path.exists(p):
        f=pd.read_parquet(p); f["t"]=pd.to_datetime(f.fundingTime,unit="ms",utc=True).dt.floor("D")
        FD[s]=pd.to_numeric(f.fundingRate,errors="coerce").groupby(f.t).sum()
fund=pd.DataFrame(FD).reindex(idx).fillna(0)
IS_END=pd.Timestamp("2024-12-31",tz="UTC")
rk=lambda x:x.where(elig).rank(axis=1,pct=True)
rvol=F["rvol_30d"]; ret7=close/close.shift(7)-1
score=rk(-F["funding_7d"])
fdays={h:fund[::-1].rolling(h,min_periods=1).sum()[::-1].shift(-1) for h in (3,7)}
def run(h=7,q=0.25,cost=0.0010,voltgt=None):
    fr=close.shift(-h)/close-1; fc=fdays[h]
    rec=[];prev=pd.Series(0.0,index=close.columns)
    for t in idx[::h]:
        m=elig.loc[t]&score.loc[t].notna()&fr.loc[t].notna()&rvol.loc[t].notna()
        if m.sum()<15: continue
        x=score.loc[t][m]; k=max(3,int(len(x)*q))
        top=x.nlargest(k).index
        r7r=ret7.loc[t][m].rank(pct=True); dhr=F["dist_high_30d"].loc[t][m].rank(pct=True)
        pool=x[(r7r<0.80)&(dhr<0.80)]
        bot=pool.nsmallest(k).index if len(pool)>=k else x.nsmallest(k).index
        w=pd.Series(0.0,index=close.columns)
        wt=(1/rvol.loc[t][top].clip(lower=0.01)); wt=wt/wt.sum()*0.5
        wb=(1/rvol.loc[t][bot].clip(lower=0.01)); wb=wb/wb.sum()*0.5
        w.loc[top]=wt; w.loc[bot]=-wb
        to=(w-prev).abs().sum(); prev=w
        gross=(w*fr.loc[t].fillna(0)).sum(); carry=(-w*fc.loc[t].fillna(0)).sum()
        rec.append(dict(t=t,net=gross+carry-to*cost))
    d=pd.DataFrame(rec).set_index("t")
    if voltgt:
        ppy=365/((d.index[1]-d.index[0]).days)
        sd=d.net.rolling(12,min_periods=6).std().shift(1); lev=(voltgt/np.sqrt(ppy)/sd).clip(upper=voltgt*3).fillna(0)
        d["raw"]=d.net; d["net"]=lev*d.net; d["lev"]=lev
    return d
def rep(n,d):
    o=[n]
    for lab,s in [("IS",d[d.index<=IS_END]),("OOS",d[d.index>IS_END])]:
        x=s.net
        if len(x)<5: continue
        eq=(1+x).cumprod(); dd=(eq/eq.cummax()-1).min()
        o.append(f"{lab}: 均值{x.mean()*100:+.2f}% t={x.mean()/(x.std()/np.sqrt(len(x))):+.2f} SR={x.mean()/x.std()*np.sqrt(365/((d.index[1]-d.index[0]).days)):+.2f} MDD={dd*100:.1f}%")
    print("  "+n, " || ".join(o[1:]))
print("== 波动率目标（替代 beta 对冲）==")
rep("原始(无杠杆)",run(7,0.25))
for v in (0.10,0.15,0.20,0.30):
    d=run(7,0.25,voltgt=v)
    rep(f"vol-target {v*100:.0f}%",d); print(f"     平均杠杆 {d.lev.mean():.2f}x 最大 {d.lev.max():.2f}x")
print("\n== 2026 年度 OOS 前瞻锁定 ==")
d=run(7,0.25)
y26=d[d.index.year==2026]
x=y26.net; eq=(1+x).cumprod()
print(f"  2026 YTD: n={len(x)} 均值{x.mean()*100:+.2f}%/周 t={x.mean()/(x.std()/np.sqrt(len(x))):+.2f} 累计{(eq.iloc[-1]-1)*100:+.1f}% MDD={(eq/eq.cummax()-1).min()*100:.1f}% 胜率{(x>0).mean()*100:.0f}%")
print("  按月累计%:",(x.groupby(x.index.month).sum()*100).round(1).to_dict())
print("\n== 交易结构 ==")
d=run(7,0.25); print(f"  平均换手 {0:.0f}")
