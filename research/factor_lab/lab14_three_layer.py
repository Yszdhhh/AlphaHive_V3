import pandas as pd, numpy as np, os, glob, warnings
warnings.filterwarnings("ignore")
OUT=r"G:\Quant test\AlphaHive_V3\research\factor_lab"; ROOT=r"C:\Users\10639\Desktop\加密\binance_free_db"
S=pd.read_pickle(os.path.join(OUT,"lab_state.pkl")); F,elig,idx,close=S["F"],S["elig"],S["idx"],S["close"]
COST=0.00166
r1=close.pct_change().where(elig); mr=r1.clip(-0.5,0.5).mean(axis=1)
uni=(1+mr.fillna(0)).cumprod()
m7=(1+mr).rolling(7).apply(np.prod,raw=True)-1; m21=(1+mr).rolling(21).apply(np.prod,raw=True)-1
crash=(m7<-0.25)|(m21<-0.25)
# ---------- L1 独立片段式仓位（每段 1/3 资金，最多 3 段并行）----------
L1=pd.Series(0.0,index=idx); segs=[]; i=60
while i<len(idx)-15:
    if crash.iloc[i] and not crash.iloc[i-5:i].any():
        segs.append(i); i+=10
    else: i+=1
print("L1 触发段数:",len(segs))
for m_i in segs:
    for kk in range(14):
        L1.iloc[m_i+1+kk]+=mr.iloc[m_i+1+kk]/3
    L1.iloc[m_i+1]-=2*COST/3; L1.iloc[m_i+14]+=2*COST/3
L1g=L1.copy()
# ---------- L2 突破（D 配置：突破+EMA55+MACD>0+低资金费；幽灵2d+吊灯3.0ATR；MAXPOS=40）----------
high_d={}; low_d={}
for f in glob.glob(os.path.join(ROOT,"raw_1h","klines","*.parquet")):
    s=os.path.basename(f).replace(".parquet","")
    if s not in close.columns: continue
    d=pd.read_parquet(f,columns=["open_time","high","low","close"])
    t=pd.to_datetime(d.open_time,unit="ms",utc=True).dt.floor("D")
    high_d[s]=pd.to_numeric(d.high,errors="coerce").groupby(t).max()
    low_d[s]=pd.to_numeric(d.low,errors="coerce").groupby(t).min()
H=pd.DataFrame(high_d).reindex(idx); Lo=pd.DataFrame(low_d).reindex(idx)
tr=np.maximum(H-Lo,np.maximum((H-close.shift(1)).abs(),(Lo-close.shift(1)).abs())); atr=tr.rolling(14).mean()
ema55=close.ewm(span=55,adjust=False).mean(); donch=close>close.shift(1).rolling(20).max()
med_f=F["funding_7d"].where(elig).median(axis=1); lof=F["funding_7d"].lt(med_f,axis=0)
MACDok=(close.ewm(span=12).mean()-close.ewm(span=26).mean())>0
sig=(elig&donch&(close>ema55)&MACDok&lof).values
c=close.values; a=atr.values
def l2_run(MAXPOS=40,mult=3.0):
    daily=np.zeros(len(idx)); cur=[]; trs=[]
    for ii in range(60,len(idx)-22):
        for (j,end,p0) in cur:
            if end==ii: daily[ii]+=(c[ii,j]/p0-1)/MAXPOS
        cur=[s for s in cur if s[1]>ii]
        for j in np.where(sig[ii])[0]:
            p0=c[ii,j]
            if not np.isfinite(p0) or p0<=0 or len(cur)>=MAXPOS: continue
            if c[ii+2,j]<=p0: k=2
            else:
                peak=max(p0,c[ii+1,j],c[ii+2,j]); k=21
                for kk in range(3,22):
                    peak=max(peak,c[ii+kk,j])
                    if c[ii+kk,j]<peak-mult*a[ii+kk,j]: k=kk; break
            cur.append((j,ii+k,p0)); daily[ii]-=COST/MAXPOS; daily[ii+k]+=COST/MAXPOS
    return pd.Series(daily,index=idx)
L2=l2_run()
# ---------- L3 资金费（周频 + VolTarget20%）----------
FD={}
for s in close.columns:
    p=os.path.join(ROOT,"history","funding",s+".parquet")
    if os.path.exists(p):
        d=pd.read_parquet(p); d["t"]=pd.to_datetime(d.fundingTime,unit="ms",utc=True).dt.floor("D")
        FD[s]=pd.to_numeric(d.fundingRate,errors="coerce").groupby(d.t).sum()
fund=pd.DataFrame(FD).reindex(idx).fillna(0)
fc=fund[::-1].rolling(7,min_periods=1).sum()[::-1].shift(-1)
fv=F["funding_7d"]; rv=F["rvol_30d"]; f7=(close.shift(-7)/close-1)
rows=[];prev=None
for t in idx[::7]:
    m=elig.loc[t]&fv.loc[t].notna()&f7.loc[t].notna()&rv.loc[t].notna()
    if m.sum()<15: continue
    x=fv.loc[t][m]; k=max(3,int(len(x)*0.33)); top=x.nsmallest(k).index; bot=x.nlargest(k).index
    cur=set(top)|set(bot); to=1-len(cur&prev)/len(cur) if prev else 1.0; prev=cur
    wl=1/rv.loc[t][top]; wl=wl/wl.sum(); wb=1/rv.loc[t][bot]; wb=wb/wb.sum()
    net=((f7.loc[t][top]*wl).sum()-fc.loc[t][top].mean()-(f7.loc[t][bot]*wb).sum()+fc.loc[t][bot].mean())/2-to*2*COST
    rows.append((t,net))
R3=pd.DataFrame(rows,columns=["t","net"]).set_index("t")
lev=(0.20/np.sqrt(52)/R3.net.rolling(12,min_periods=6).std().shift(1)).clip(upper=1.0).fillna(0.5)
R3["net_l"]=R3.net*lev
L3=pd.Series(0.0,index=idx)
for t,val in R3.net_l.items():
    ii=idx.get_loc(t)
    for kk in range(min(7,len(idx)-ii-1)): L3.iloc[ii+kk]+=val/7
# ---------- 合并：各层按目标年化波动归一后等风险加权 ----------
def norm_vol(x,target):
    v=x.std()*np.sqrt(365)
    return x*(target/v)
W={"L1崩盘反弹":(L1,0.10),"L2趋势突破":(L2,0.15),"L3资金费":(L3,0.12)}
parts={}
for nm,(x,tgt) in W.items():
    parts[nm]=x  # 各层内部已按自身名义记账
comb=0.25*L1/ (L1.std()*np.sqrt(365)/0.10) + 0.25*L2/(L2.std()*np.sqrt(365)/0.15) + 0.5*L3/(L3.std()*np.sqrt(365)/0.12)
def st(x,lab):
    eq=(1+x).cumprod(); return f"{lab}: SR={x.mean()/x.std()*np.sqrt(365):+.2f} 累计={eq.iloc[-1]-1:+.1%} MDD={(eq/eq.cummax()-1).min():.1%} 波动={x.std()*np.sqrt(365):.1%}"
print("\n== 三层等风险组合（25%/25%/50% 风险预算）==")
for nm,x in [("L1等权原始",L1),("L2原始",L2),("L3原始",L3),("组合",comb)]: print("  ",st(x,nm))
print("  IS:",st(comb[comb.index<="2024-12-31"],"2021-2024"),"| OOS:",st(comb[comb.index>"2024-12-31"],"2025-2026"))
print("  逐年:",(comb.groupby(comb.index.year).apply(lambda s:(1+s).prod()-1)*100).round(1).to_dict())
print("  L2 仓位覆盖率: 平均同时在仓 %.1f/40"%(L2.abs().mean()/ (COST/40)/ 1 if False else float((L2!=0).mean()*100)),"%交易日有持仓变动")
comb.to_csv(os.path.join(OUT,"three_layer_daily.csv"))
R3.to_csv(os.path.join(OUT,"layer3_weekly.csv"))
