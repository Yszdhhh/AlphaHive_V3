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
med_f=F["funding_7d"].where(elig).median(axis=1); lof=F["funding_7d"].lt(med_f,axis=0)
c=close.values; a=atr.values
def run(mask,mult=2.5,MAXPOS=40):
    sg=mask.values; daily=np.zeros(len(idx)); cur=[]; ntr=0
    for i in range(60,len(idx)-22):
        # 先结算当天到期的仓位
        for (j,end,p0) in cur:
            if end==i: daily[i]+=(c[i,j]/p0-1)/MAXPOS
        cur=[s for s in cur if s[1]>i]
        for j in np.where(sg[i])[0]:
            p0=c[i,j]
            if not np.isfinite(p0) or p0<=0 or len(cur)>=MAXPOS: continue
            if c[i+2,j]<=p0: k=2
            else:
                peak=max(p0,c[i+1,j],c[i+2,j]); k=21
                for kk in range(3,22):
                    peak=max(peak,c[i+kk,j])
                    if c[i+kk,j]<peak-mult*a[i+kk,j]: k=kk; break
            cur.append((j,i+k,p0)); daily[i]-=COST/MAXPOS; daily[i+k]+=COST/MAXPOS; ntr+=1
    return pd.Series(daily,index=idx)[idx>"2021-09-01"], ntr
MACDok=(close.ewm(span=12).mean()-close.ewm(span=26).mean())>0
base=elig&donch&(close>ema55)
variants={"A. 突破+EMA55":base,"B. +低资金费":base&lof,"C. +MACD>0":base&MACDok,"D. +MACD+低费":base&MACDok&lof,
 "E. 突破+MACD(无EMA55)":elig&donch&MACDok,"F. EMA55回踩不破":elig&(Lo.rolling(2).min()<ema55)&(close>ema55)&(close.shift(1)>ema55.shift(1))}
print("== L2 入场过滤器消融（修好结算顺序后；MAXPOS=40；扣16.6bps；吊灯2.5ATR+幽灵2d）==")
for nm,m in variants.items():
    s,ntr=run(m); isr=s[s.index<="2024-12-31"]; oos=s[s.index>"2024-12-31"]
    print(f"  {nm:22s} 笔数={ntr:5d} SR={s.mean()/s.std()*np.sqrt(365):+.2f} 年化={s.mean()*365*100:+.1f}% | IS累计={isr.sum()*100:+.1f}pp | OOS累计={oos.sum()*100:+.1f}pp 波动={s.std()*np.sqrt(365)*100:.1f}%")
print("\n== 吊灯倍数敏感性（D. +MACD+低费）==")
for mult in [1.5,2.0,2.5,3.0,4.0]:
    s,ntr=run(base&MACDok&lof,mult); print(f"  {mult}×ATR: SR={s.mean()/s.std()*np.sqrt(365):+.2f} 年化={s.mean()*365*100:+.1f}% OOS={s[s.index>'2024-12-31'].sum()*100:+.1f}pp")
print("\n== 仓位上限敏感性（D）==")
for mp in [20,40,80]:
    s,ntr=run(base&MACDok&lof,2.5,mp); print(f"  MAXPOS={mp}: SR={s.mean()/s.std()*np.sqrt(365):+.2f} 年化={s.mean()*365*100:+.1f}% OOS={s[s.index>'2024-12-31'].sum()*100:+.1f}pp")
