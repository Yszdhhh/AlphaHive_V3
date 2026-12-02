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
IS_END=pd.Timestamp("2024-12-31",tz="UTC")
rk=lambda x:x.where(elig).rank(axis=1,pct=True); rvol=F["rvol_30d"]; ret7=close/close.shift(7)-1
fr=close.shift(-7)/close-1; fc=fund[::-1].rolling(7,min_periods=1).sum()[::-1].shift(-1)
score=rk(-F["funding_7d"])
rec=[];prev=pd.Series(0.0,index=close.columns)
for t in idx[::7]:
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
    rec.append(dict(t=t,price=(w*fr.loc[t].fillna(0)).sum(),funding=(-w*fc.loc[t].fillna(0)).sum(),cost=to*0.0010,
                    top_ret=fr.loc[t][top].mean(),bot_ret=fr.loc[t][bot].mean(),mkt=fr.loc[t][m].mean()))
c=pd.DataFrame(rec).set_index("t"); c["net"]=c.price+c.funding-c.cost
for lab,s in [("IS(21-24)",c[c.index<=IS_END]),("OOS(25-26)",c[c.index>IS_END])]:
    x=s.net; print(f"{lab}: 净{x.mean()*100:+.2f}% t={x.mean()/(x.std()/np.sqrt(len(x))):+.2f} | 价格腿{s.price.mean()*100:+.2f}% 资金费{s.funding.mean()*100:+.2f}% 成本{s.cost.mean()*100:.2f}%")
print("\n== 只保留资金费腿(价格腿=0)：=仅收租，不赌方向 ==")
for lab,s in [("IS(21-24)",c[c.index<=IS_END]),("OOS(25-26)",c[c.index>IS_END])]:
    x=s.funding-s.cost
    print(f"{lab}: 净{x.mean()*100:+.3f}%/周 t={x.mean()/(x.std()/np.sqrt(len(x))):+.2f} 胜率{(x>0).mean()*100:.0f}% 年化{x.mean()*52*100:+.1f}%")
print("\n月度资金费腿净(25-26) %:", ((c[c.index>IS_END].funding-c[c.index>IS_END].cost).groupby([c[c.index>IS_END].index.year,c[c.index>IS_END].index.month]).sum()*100).round(2).to_dict())
print("\n价格腿对市场篮子回归 β:", np.polyfit(c.mkt.dropna(),c.price.dropna(),1)[0].round(3), " 相关:", round(c.price.corr(c.mkt),3))
