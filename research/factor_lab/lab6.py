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
rk=lambda x:x.where(elig).rank(axis=1,pct=True)
rvol=F["rvol_30d"]; ret7=close/close.shift(7)-1
# 标的池：只做 BTC/ETH/SOL 等主流 (流动性前 15) 之外的 alt，且用 alt 篮子做 beta 基准
score = rk(-F["funding_7d"])
fcache={h:fund[::-1].rolling(h,min_periods=1).sum()[::-1].shift(-1) for h in (3,7)}
def run(h=7,q=0.25,beta=1.0,cost=0.0010,inv_vol=True):
    fr=close.shift(-h)/close-1; fc=fcache[h]
    rec=[];prev=pd.Series(0.0,index=close.columns)
    for t in idx[::h]:
        m=elig.loc[t]&score.loc[t].notna()&fr.loc[t].notna()&rvol.loc[t].notna()
        if m.sum()<15: continue
        x=score.loc[t][m]; k=max(3,int(len(x)*q))
        top=x.nlargest(k).index
        r7_rk=ret7.loc[t][m].rank(pct=True); dh_rk=F["dist_high_30d"].loc[t][m].rank(pct=True)
        pool=x[(r7_rk<0.80)&(dh_rk<0.80)]
        bot=pool.nsmallest(k).index if len(pool)>=k else x.nsmallest(k).index
        w=pd.Series(0.0,index=close.columns)
        if inv_vol:
            wt=(1/rvol.loc[t][top].clip(lower=0.01)); wt=wt/wt.sum()*0.5
            wb=(1/rvol.loc[t][bot].clip(lower=0.01)); wb=wb/wb.sum()*0.5
        else:
            wt=pd.Series(0.5/len(top),index=top); wb=pd.Series(0.5/len(bot),index=bot)
        w.loc[top]=wt; w.loc[bot]=-wb
        to=(w-prev).abs().sum(); prev=w
        gross=(w*fr.loc[t].fillna(0)).sum(); carry=(-w*fc.loc[t].fillna(0)).sum()
        mkt=fr.loc[t][m].mean()          # 等权 alt 篮子 = 对的 beta 基准
        rec.append(dict(t=t,gross=gross,carry=carry,to=to,net=gross+carry-to*cost,mkt=mkt))
    d=pd.DataFrame(rec).set_index("t")
    if beta: d["net"]=d.net-beta*d.mkt    # 持有 beta*mkt 反向敞口(用 BTC 永续对冲)
    return d
def rep(name,d):
    h=round(365/(d.index[1]-d.index[0]).days) if len(d)>1 else 52
    ppy=365/((d.index[1]-d.index[0]).days) if len(d)>1 else 52
    out=[name]
    for lab,s in [("IS",d[d.index<=IS_END]),("OOS",d[d.index>IS_END])]:
        x=s.net
        if len(x)<5: continue
        eq=(1+x).cumprod(); dd=(eq/eq.cummax()-1).min()
        out.append(f"  {lab}: 均值{x.mean()*100:+.2f}%/期 t={x.mean()/(x.std()/np.sqrt(len(x))):+.2f} SR={x.mean()/x.std()*np.sqrt(ppy):+.2f} MDD={dd*100:.1f}% 相关β={x.corr(s.mkt):+.2f}")
    yrs=(d.net.groupby(d.index.year).sum()*100).round(1).to_dict()
    out.append(f"  逐年累计:{yrs}")
    print("\n".join(out))
base=run(7,0.25,0.0)
rep("A. 基线(未对冲 β)",base)
rep("B. β 对冲 0.5×",run(7,0.25,0.5))
rep("C. β 对冲 1.0×(完全中性)",run(7,0.25,1.0))
rep("D. β 对冲 1.0× + 3 日频",run(3,0.25,1.0))
rep("E. β 对冲 1.0× + 等权(不逆波动)",run(7,0.25,1.0,inv_vol=False))
# 用最优(beta=1,h=7)做逐周分位
d=run(7,0.25,1.0)
d.to_csv(os.path.join(OUT,"funding_betahedged_weekly.csv"))
print("\n未对冲 vs 对冲 收益差集中在:",[str(t.date()) for t in (base.net-d.net).nlargest(4).index])