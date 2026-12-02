import pandas as pd, numpy as np, os, warnings
warnings.filterwarnings("ignore")
OUT=r"G:\Quant test\tmp\factor_lab"; ROOT=r"C:\Users\10639\Desktop\加密\binance_free_db"
S=pd.read_pickle(os.path.join(OUT,"lab_state.pkl")); F,elig,idx,close=S["F"],S["elig"],S["idx"],S["close"]
FD={}
for s in close.columns:
    p=os.path.join(ROOT,"history","funding",s+".parquet")
    if os.path.exists(p):
        f=pd.read_parquet(p); f["t"]=pd.to_datetime(f.fundingTime,unit="ms",utc=True).dt.floor("D")
        FD[s]=pd.to_numeric(f.fundingRate,errors="coerce").groupby(f.t).sum()
fund=pd.DataFrame(FD).reindex(idx).fillna(0)
IS_END=pd.Timestamp("2024-12-31",tz="UTC")
def fwdret(h): return close.shift(-h)/close-1
def ffwd(h): return fund[::-1].rolling(h,min_periods=1).sum()[::-1].shift(-1)
def run(fac,h=7,q=0.2,cost=0.0010):
    fr,fc=fwdret(h),ffwd(h);rec=[];prev=None
    for t in idx[::h]:
        m=elig.loc[t]&fac.loc[t].notna()&fr.loc[t].notna()
        if m.sum()<15: continue
        x=fac.loc[t][m];k=max(3,int(len(x)*q));top=x.nlargest(k).index;bot=x.nsmallest(k).index
        cur=set(top)|set(bot);to=1-len(cur&prev)/len(cur) if prev else 1.0;prev=cur
        uni=fr.loc[t][m].mean()
        L=fr.loc[t][top].mean()-fc.loc[t][top].mean(); Sh=-fr.loc[t][bot].mean()+fc.loc[t][bot].mean()
        rec.append(dict(t=t,net=L+Sh-to*4*cost,long_x=fr.loc[t][top].mean()-uni,short_x=uni-fr.loc[t][bot].mean(),
                        carry=fc.loc[t][bot].mean()-fc.loc[t][top].mean(),top=list(top),bot=list(bot),ppy=365/h))
    return pd.DataFrame(rec).set_index("t")
def stats(d,col="net"):
    ppy=d.ppy.iloc[0];o=[]
    for lab,x in [("IS",d[d.index<=IS_END][col]),("OOS",d[d.index>IS_END][col])]:
        o.append(f"{lab} {x.mean()*100:+.2f}%/期 t={x.mean()/(x.std()/np.sqrt(len(x))):+.2f} SR={x.mean()/x.std()*np.sqrt(ppy):+.2f}")
    return " | ".join(o)
def voltgt(d,ann=0.20):
    ppy=d.ppy.iloc[0];tgt=ann/np.sqrt(ppy)
    sd=d.net.rolling(12,min_periods=6).std().shift(1)
    lev=(tgt/sd).clip(upper=1.5).fillna(0.5)
    r=lev*d.net;eq=(1+r).cumprod();dd=eq/eq.cummax()-1
    yrs=(d.index[-1]-d.index[0]).days/365
    return f"目标年化波动20%：CAGR {eq.iloc[-1]**(1/yrs)-1:+.1%}  年化SR {r.mean()/r.std()*np.sqrt(ppy):.2f}  MDD {dd.min():.1%}  平均杠杆 {lev.mean():.2f}x", r
rk=lambda x:x.where(elig).rank(axis=1,pct=True)
fam={"费率水平(-funding_7d)":-F["funding_7d"],"费率变化(-funding_chg_7d)":-F["funding_chg_7d"],
     "费率合成(水平+变化)":rk(-F["funding_7d"])+rk(-F["funding_chg_7d"])}
for n,fac in fam.items():
    print("==",n)
    for h in [3,7]:
        for q in [0.2,0.33]:
            d=run(fac,h=h,q=q); print(f"  h={h}d q={q:.2f}: {stats(d)}  | 多腿超额 {d.long_x.mean()*100:+.2f}% 空腿超额 {d.short_x.mean()*100:+.2f}% 资金费 {d.carry.mean()*100:+.2f}%")
d=run(fam["费率合成(水平+变化)"],h=7,q=0.33)
print("\n合成·周频·三分位 逐年净%/周:",(d.net.groupby(d.index.year).mean()*100).round(2).to_dict())
print("成本敏感：20bps 单边 →",stats(run(fam["费率合成(水平+变化)"],h=7,q=0.33,cost=0.002)))
s,r=voltgt(d); print(s)
eqo=(1+r[r.index>IS_END]).cumprod(); print("  其中 OOS(2025-01 起) 累计 %+.1f%%, MDD %.1f%%"%((eqo.iloc[-1]-1)*100,(eqo/eqo.cummax()-1).min()*100))
# 空腿是否被少数币逼空：最差 5 周
w=d.sort_values("net").head(5); print("最差5周:",[(str(i.date()),round(v*100,1)) for i,v in w.net.items()])
# 最常进空腿/多腿的币
from collections import Counter
print("空腿常客:",Counter(sum(d.bot.tolist(),[])).most_common(6)); print("多腿常客:",Counter(sum(d.top.tolist(),[])).most_common(6))
# 与市场相关
btc7=fwdret(7)["BTCUSDT"].reindex(d.index); print("与 BTC 周收益相关 %.2f"%d.net.corr(btc7))
d.drop(columns=["top","bot"]).to_csv(os.path.join(OUT,"funding_combo_weekly.csv"))
