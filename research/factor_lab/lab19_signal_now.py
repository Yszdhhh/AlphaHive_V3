import pandas as pd, numpy as np, os, glob, warnings
warnings.filterwarnings("ignore")
OUT=r"G:\Quant test\AlphaHive_V3\research\factor_lab"; ROOT=r"C:\Users\10639\Desktop\加密\binance_free_db"
S=pd.read_pickle(os.path.join(OUT,"lab_state.pkl")); F,elig,idx,close=S["F"],S["elig"],S["idx"],S["close"]
T=idx[-1]
r1=close.pct_change().where(elig); mr=r1.clip(-0.5,0.5).mean(axis=1)
m7=(1+mr).rolling(7).apply(np.prod,raw=True)-1; m21=(1+mr).rolling(21).apply(np.prod,raw=True)-1
print(f"山寨等权 7日={m7.loc[T]*100:+.2f}% 21日={m21.loc[T]*100:+.2f}% | L1触发={'是' if (m7.loc[T]<-0.25 or m21.loc[T]<-0.25) else '否'}")
fv=F["funding_7d"].loc[T]; rv=F["rvol_30d"].loc[T]; m=elig.loc[T]&fv.notna()&rv.notna()
x=fv[m]; k=max(3,int(len(x)*0.33)); top=x.nsmallest(k); bot=x.nlargest(k)
print(f"\nL3 多头腿(低费率,{len(top)}): "+", ".join(f"{s}({v*100:+.3f}%)" for s,v in top.items()))
print(f"L3 空头腿(高费率,{len(bot)}): "+", ".join(f"{s}({v*100:+.3f}%)" for s,v in bot.items()))
ema=close.ewm(span=55,adjust=False).mean(); donch=close>close.shift(1).rolling(20).max()
MACDok=(close.ewm(span=12).mean()-close.ewm(span=26).mean())>0
up=(elig.loc[T]&(close.loc[T]>ema.loc[T])&MACDok.loc[T])
print(f"\nL2 今日 突破+EMA55+MACD 候选: {donch.loc[T][elig.loc[T]].sum()} 个突破20日新高: {list(donch.loc[T][elig.loc[T]].index)}")
print(f"   仅在 EMA55 之上且 MACD>0 的币: {list(up[up].index)}")
print(f"   BTC={float(close['BTCUSDT'].loc[T]):.0f} EMA55={float(ema['BTCUSDT'].loc[T]):.0f} MACD>0={bool(MACDok['BTCUSDT'].loc[T])}")
print(f"   全池 7日涨幅中位={float(mr.loc[idx[-8]:].sum()*100):.2f}%")
