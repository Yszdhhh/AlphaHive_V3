import pandas as pd, numpy as np, os, glob, warnings
warnings.filterwarnings("ignore")
OUT=r"G:\Quant test\AlphaHive_V3\research\factor_lab"; ROOT=r"C:\Users\10639\Desktop\加密\binance_free_db"
S=pd.read_pickle(os.path.join(OUT,"lab_state.pkl")); F,elig,idx,close=S["F"],S["elig"],S["idx"],S["close"]
COST=0.00166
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
med_f=F["funding_7d"].where(elig).median(axis=1)
sig=(elig&donch&(close>ema55)&F["funding_7d"].lt(med_f,axis=0)).values
c=close.values; a=atr.values
MAXPOS=40
daily=np.zeros(len(idx)); cur=[]
for i in range(60,len(idx)-22):
    cur=[s for s in cur if s[1]>i]
    for j in np.where(sig[i])[0]:
        p0=c[i,j]
        if not np.isfinite(p0) or p0<=0 or len(cur)>=MAXPOS: continue
        if c[i+2,j]<=p0:
            k=2
        else:
            peak=max(p0,c[i+1,j],c[i+2,j]); k=21
            for kk in range(3,22):
                peak=max(peak,c[i+kk,j])
                if c[i+kk,j]<peak-2.5*a[i+kk,j]: k=kk; break
        cur.append((j,i+k,p0)); daily[i]-=COST/MAXPOS
    for (j,end,p0) in cur:
        if end==i: daily[i]+=(c[i,j]/p0-1)/MAXPOS
s=pd.Series(daily,index=idx); s=s[s.index>"2021-09-01"]
print("非零日数:",int((s!=0).sum()),"总和:",round(float(s.sum()),4))
eq=(1+s).cumprod()
print(f"L2: 年化SR={s.mean()/s.std()*np.sqrt(365):+.2f} 累计={eq.iloc[-1]-1:+.1%} MDD={(eq/eq.cummax()-1).min():.1%} 年化={(eq.iloc[-1])**(365/len(s))-1:+.1%}")
for per in ["IS","OOS"]:
    x=s[s.index<="2024-12-31"] if per=="IS" else s[s.index>"2024-12-31"]
    print(f"   {per}: SR={x.mean()/x.std()*np.sqrt(365):+.2f} 累计={(1+x).prod()-1:+.1%}")
s.to_csv(os.path.join(OUT,"layer2_daily.csv"))
