import pandas as pd, numpy as np, os, warnings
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
# 2025-2026 月度分解：价格腿、资金费腿、成本
fr=close.shift(-7)/close-1; fc=fund[::-1].rolling(7,min_periods=1).sum()[::-1].shift(-1)
rk=lambda x:x.where(elig).rank(axis=1,pct=True); rvol=F["rvol_30d"]; ret7=close/close.shift(7)-1
score=rk(-F["funding_7d"]); rec=[]; prev=pd.Series(0.0,index=close.columns)
for t in idx[::7]:
    if t<pd.Timestamp("2025-01-01",tz="UTC"): continue
    m=elig.loc[t]&score.loc[t].notna()&fr.loc[t].notna()&rvol.loc[t].notna()
    if m.sum()<15: continue
    x=score.loc[t][m]; k=max(3,int(len(x)*0.25)); top=x.nlargest(k).index
    r7r=ret7.loc[t][m].rank(pct=True); dhr=F["dist_high_30d"].loc[t][m].rank(pct=True)
    pool=x[(r7r<0.80)&(dhr<0.80)]; bot=pool.nsmallest(k).index if len(pool)>=k else x.nsmallest(k).index
    w=pd.Series(0.0,index=close.columns)
    wt=(1/rvol.loc[t][top].clip(lower=0.01)); wt=wt/wt.sum()*0.5
    wb=(1/rvol.loc[t][bot].clip(lower=0.01)); wb=wb/wb.sum()*0.5
    w.loc[top]=wt; w.loc[bot]=-wb
    to=(w-prev).abs().sum(); prev=w
    rec.append(dict(t=t,price=(w*fr.loc[t].fillna(0)).sum(),funding=(-w*fc.loc[t].fillna(0)).sum(),cost=to*0.0010))
d=pd.DataFrame(rec).set_index("t")
d["net"]=d.price+d.funding-d.cost
m=d.groupby([d.index.year,d.index.month]).sum()*100
print("月度分解 (价格腿 / 资金费腿 / 成本 / 净):")
print(m.round(2).to_string())
print("\n2025+ 合计: 价格腿 %+.1f%% 资金费 %+.1f%% 成本 %.1f%% 净 %+.1f%%"%(d.price.sum()*100,d.funding.sum()*100,d.cost.sum()*100,d.net.sum()*100))
print("月度净胜率: %.0f%% (%d/%d)"%((m.net>0).mean()*100,(m.net>0).sum(),len(m)))
