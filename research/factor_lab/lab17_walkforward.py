import pandas as pd, numpy as np, os, glob, warnings
warnings.filterwarnings("ignore")
OUT=r"G:\Quant test\AlphaHive_V3\research\factor_lab"; ROOT=r"C:\Users\10639\Desktop\加密\binance_free_db"
S=pd.read_pickle(os.path.join(OUT,"lab_state.pkl")); F,elig,idx,close=S["F"],S["elig"],S["idx"],S["close"]
COST=0.00166
r1=close.pct_change().where(elig); mr=r1.clip(-0.5,0.5).mean(axis=1)
m7=(1+mr).rolling(7).apply(np.prod,raw=True)-1; m21=(1+mr).rolling(21).apply(np.prod,raw=True)-1
crash=(m7<-0.25)|(m21<-0.25)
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
sig=(elig&donch&(close>ema55)&MACDok&lof)
c=close.values; a=atr.values; sg=sig.values
def l2(MAXPOS=40,mult=3.0):
    daily=np.zeros(len(idx)); cur=[]; exits=[]
    for ii in range(60,len(idx)-22):
        for (j,end,p0) in cur:
            if end==ii: daily[ii]+=(c[ii,j]/p0-1)/MAXPOS
        cur=[s for s in cur if s[1]>ii]
        for j in np.where(sg[ii])[0]:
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
L2=l2()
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
    rows.append((t,(f7.loc[t][top]*wl).sum()-fc.loc[t][top].mean()-(f7.loc[t][bot]*wb).sum()+fc.loc[t][bot].mean()-to*2*COST*2))
R3=pd.DataFrame(rows,columns=["t","net"]).set_index("t")
lev=(0.20/np.sqrt(52)/R3.net.rolling(12,min_periods=6).std().shift(1)).clip(upper=1.0).fillna(0.5)
R3["net_l"]=R3.net*lev
L3=pd.Series(0.0,index=idx)
for t,val in R3.net_l.items():
    ii=idx.get_loc(t)
    for kk in range(min(7,len(idx)-ii-1)): L3.iloc[ii+kk]+=val/7
L1=pd.Series(0.0,index=idx); i=60
while i<len(idx)-15:
    if crash.iloc[i] and not crash.iloc[i-5:i].any():
        for kk in range(14): L1.iloc[i+1+kk]+=mr.iloc[i+1+kk]/3
        i+=10
    else: i+=1
def walkfwd(rule,start="2022-01-01"):
    idxf=idx[idx>=start]
    w=[]
    for m0 in range(0,len(idxf)-365,180):     # 每半年用过去365天重估
        hist_end=idxf[m0]; f=(hist_end-pd.Timedelta(days=365))
        levs={}
        for nm,ser,tgt in rule:
            h=ser[(ser.index>f)&(ser.index<=hist_end)]
            levs[nm]=min(tgt/(h.std()*np.sqrt(365)),3.0) if h.std()>0 else 1.0
        fwd_end=idxf[min(m0+180,len(idxf)-1)]
        seg=(idxf[m0],fwd_end)
        for nm,ser,tgt in rule:
            v=ser[(ser.index>seg[0])&(ser.index<=seg[1])]*levs[nm]
            for t,x in v.items(): w.append((t,nm,x))
    return pd.DataFrame(w,columns=["t","layer","r"]).pivot_table(index="t",columns="layer",values="r",aggfunc="sum").fillna(0)
W=[("L2",L2,0.15),("L3",L3,0.12),("L1",L1,0.10)]
wf=walkfwd(W)
wf["comb"]=wf.sum(axis=1)
print("== 走查（Walk-forward 半年重估杠杆，目标年化波动 L2 15%/L3 12%/L1 10%）==")
x=wf["comb"]; eq=(1+x).cumprod()
print(f"  组合: SR={x.mean()/x.std()*np.sqrt(365):+.2f} 累计={eq.iloc[-1]-1:+.1%} MDD={(eq/eq.cummax()-1).min():.1%} 波动={x.std()*np.sqrt(365):.1%} 起始={x.index[0].date()} (n={len(x)}天)")
print("  逐年:",(x.groupby(x.index.year).apply(lambda s:(1+s).prod()-1)*100).round(1).to_dict())
print("  分层贡献(SR):",{k:round(float(wf[k].mean()/wf[k].std()*np.sqrt(365)),2) for k in ["L1","L2","L3"]})
wf.to_csv(os.path.join(OUT,"walkforward_three_layer.csv"))
