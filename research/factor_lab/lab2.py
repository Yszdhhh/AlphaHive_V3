import pandas as pd, numpy as np, os, glob, warnings
warnings.filterwarnings("ignore")
OUT=r"G:\Quant test\tmp\factor_lab"; ROOT=r"C:\Users\10639\Desktop\加密\binance_free_db"
S=pd.read_pickle(os.path.join(OUT,"lab_state.pkl")); F,elig,fwd7,fwd1,idx,close=S["F"],S["elig"],S["fwd7"],S["fwd1"],S["idx"],S["close"]
FD={}
for s in close.columns:
    p=os.path.join(ROOT,"history","funding",s+".parquet")
    if os.path.exists(p):
        f=pd.read_parquet(p); f["t"]=pd.to_datetime(f.fundingTime,unit="ms",utc=True).dt.floor("D")
        FD[s]=pd.to_numeric(f.fundingRate,errors="coerce").groupby(f.t).sum()
fund=pd.DataFrame(FD).reindex(idx).fillna(0)
ffwd7=fund[::-1].rolling(7,min_periods=1).sum()[::-1].shift(-1)   # t+1..t+7 资金费合计
rvol=F["rvol_30d"]
IS_END=pd.Timestamp("2024-12-31",tz="UTC")
COST_1WAY=0.0010   # 手续费+滑点 10bps 单边
def run(fac,step=7,fwd=fwd7,ffwd=ffwd7,q=0.2,volneutral=False):
    rec=[];prev=None
    for t in idx[::step]:
        m=elig.loc[t]&fac.loc[t].notna()&fwd.loc[t].notna()&rvol.loc[t].notna()
        if m.sum()<15: continue
        x=fac.loc[t][m];k=max(3,int(len(x)*q))
        top=x.nlargest(k).index;bot=x.nsmallest(k).index
        rt,rb=fwd.loc[t][top],fwd.loc[t][bot]
        w=1.0
        if volneutral: w=rvol.loc[t][top].mean()/rvol.loc[t][bot].mean()  # 低波腿加杠杆至等波
        cur=set(top)|set(bot); to=1-len(cur&prev)/len(cur) if prev else 1.0; prev=cur
        gross=rt.mean()-w*rb.mean() if not volneutral else w*rb.mean()-rt.mean()
        carry=(-ffwd.loc[t][top].mean()+w*ffwd.loc[t][bot].mean()) if not volneutral else (-w*ffwd.loc[t][bot].mean()+ffwd.loc[t][top].mean())
        cost=to*2*2*COST_1WAY*(1+w)/2
        rec.append(dict(t=t,gross=gross,carry=carry,net=gross+carry-cost,top_mean=rt.mean(),top_med=rt.median(),bot_mean=rb.mean(),bot_med=rb.median(),uni_mean=fwd.loc[t][m].mean()))
    return pd.DataFrame(rec).set_index("t")
def summ(df,col="net",per=52):
    out={}
    for lab,sub in [("ALL",df),("IS",df[df.index<=IS_END]),("OOS",df[df.index>IS_END])]:
        x=sub[col].dropna()
        out[lab]=f"{x.mean()*100:+.2f}%/期 t={x.mean()/(x.std()/np.sqrt(len(x))):+.2f} SR={x.mean()/x.std()*np.sqrt(per):+.2f} n={len(x)}"
    return out
def qtab(fac,name):
    rows=[]
    for t in idx[::7]:
        m=elig.loc[t]&fac.loc[t].notna()&fwd7.loc[t].notna()
        if m.sum()<15: continue
        qq=pd.qcut(fac.loc[t][m].rank(method="first"),5,labels=False)
        r=fwd7.loc[t][m]
        for k in range(5): rows.append((k,r[qq==k].mean(),r[qq==k].median()))
    q=pd.DataFrame(rows,columns=["q","mean","med"]).groupby("q").mean()*100
    print(f"  {name} 五分位(低→高) 7d 均值%:",q["mean"].round(2).tolist()," 中位%:",q["med"].round(2).tolist())
print("== 1. 均值 vs 中位：低波异象是不是被尾部掩盖")
for n in ["idio_vol_60d","rvol_30d","max_ret_30d","amihud_30d","skew_60d","funding_7d","dist_high_30d"]: qtab(F[n],n)
print("\n== 2. 策略级回测（周频、10bps 单边成本、含资金费）")
tests={
 "BAB低波多/高波空(等波)":(F["idio_vol_60d"],dict(volneutral=True)),
 "资金费：空高费/多低费":(-F["funding_7d"],{}),
 "资金费变化：空费率上升":(-F["funding_chg_7d"],{}),
 "近30日高点(多近高/空远离)":(F["dist_high_30d"],{}),
 "Amihud 多非流动/空流动":(F["amihud_30d"],{}),
}
store={}
for name,(fac,kw) in tests.items():
    df=run(fac,**kw); store[name]=df
    s=summ(df); print(f"- {name}\n    净 ALL {s['ALL']}\n    净 IS  {s['IS']}\n    净 OOS {s['OOS']}\n    其中毛 {df.gross.mean()*100:+.2f}% / 资金费 {df.carry.mean()*100:+.2f}% / 每期")
# 组合：IS 选因子（t7d_IS 绝对值>2）等权符号秩
sel={"idio_vol_60d":-1,"rvol_30d":-1,"max_ret_30d":-1,"funding_7d":-1,"rev_7d":+1,"funding_x_rev":+1}
def rk(x): return x.where(elig).rank(axis=1,pct=True)
comp=sum(sgn*rk(F[n]) for n,sgn in sel.items())/len(sel)
print("\n== 3. IS 选定组合（2022-2024 选、2025-26 纯样本外）:",sel)
qtab(comp,"combo")
for nm,kw in [("等额多空",{}),("等波多空",{"volneutral":False})]:
    pass
df=run(comp); s=summ(df)
print("  等额多空 净 IS ",s["IS"]); print("  等额多空 净 OOS",s["OOS"]); print(f"  毛 {df.gross.mean()*100:+.2f}% 资金费 {df.carry.mean()*100:+.2f}%")
# 只做多版本：组合 top 五分位 vs 全池等权 vs BTC
lo=df.top_mean-df.uni_mean
print("  只做多 top 五分位相对全池等权超额: IS %.2f%%/周 OOS %.2f%%/周"%(lo[lo.index<=IS_END].mean()*100,lo[lo.index>IS_END].mean()*100))
# 资金费+低波 二因子
comp2=(rk(-F["funding_7d"])+rk(-F["idio_vol_60d"]))/2
df2=run(comp2); s2=summ(df2)
print("\n== 4. 二因子 低波+低资金费 等额多空: IS",s2["IS"]," | OOS",s2["OOS"])
df2b=run(comp2,volneutral=False)
# 逐年
for nm,d in [("combo",df),("低波+低费",df2),("资金费",store["资金费：空高费/多低费"]),("BAB",store["BAB低波多/高波空(等波)"])]:
    print("  ",nm,"逐年净%/周:",(d.net.groupby(d.index.year).mean()*100).round(2).to_dict(),"MDD(累计和)%.1f%%"%(((d.net.cumsum()-d.net.cumsum().cummax()).min())*100))
pd.concat({k:v.net for k,v in {**store,"combo":df,"lowvol_lowfund":df2}.items()},axis=1).to_csv(os.path.join(OUT,"strategy_weekly_net.csv"))
