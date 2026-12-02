import pandas as pd, numpy as np, os, warnings
warnings.filterwarnings("ignore")
ROOT=r"C:\Users\10639\Desktop\加密\binance_free_db"
fwd=pd.read_csv(r"G:\Quant test\tmp\ahv3_shadow\reports\forward_replay_returns.csv")
print("Cols:", fwd.columns.tolist()[:6])
fwd["ts"]=pd.to_datetime(fwd["timestamp_ms"],unit="ms",utc=True)
COST_RT=0.00166
kl_cache={}; rows_1h=[]
for _,r in fwd.iterrows():
    s=r["symbol"]
    if s not in kl_cache:
        p=os.path.join(ROOT,"raw_1h","klines",s+".parquet")
        if os.path.exists(p):
            d=pd.read_parquet(p,columns=["open_time","high","low","close"]).sort_values("open_time")
            d["t"]=pd.to_datetime(d.open_time,unit="ms",utc=True)
            for c in ["high","low","close"]: d[c]=pd.to_numeric(d[c],errors="coerce")
            tr1=np.maximum(d["high"]-d["low"], np.maximum((d["high"]-d["close"].shift(1)).abs(), (d["low"]-d["close"].shift(1)).abs()))
            d["atr22"]=tr1.rolling(22).mean()
            kl_cache[s]=d.drop_duplicates("t").set_index("t")
        else: kl_cache[s]=None
    d=kl_cache[s]
    if d is None or r["ts"] not in d.index: continue
    loc=d.index.get_loc(r["ts"])
    if loc+168>=len(d): continue
    p0=d["close"].iloc[loc]
    r24=d["close"].iloc[loc+24]/p0 - 1 - COST_RT
    r168=d["close"].iloc[loc+168]/p0 - 1 - COST_RT
    if d["close"].iloc[loc+4] <= p0:
        r_gh24 = d["close"].iloc[loc+4]/p0 - 1 - COST_RT
        r_gh_ch = r_gh24
    else:
        r_gh24 = r24
        peak = d["close"].iloc[loc:loc+5].max()
        r_gh_ch = r168
        for k in range(5, 169):
            ck = d["close"].iloc[loc+k]; ak = d["atr22"].iloc[loc+k]
            peak = max(peak, ck)
            if ck < peak - 3.0 * ak:
                r_gh_ch = ck/p0 - 1 - COST_RT
                break
    rows_1h.append((r["trigger"], r24, r168, r_gh24, r_gh_ch))
df1h=pd.DataFrame(rows_1h,columns=["trig","fix24","fix168","ghost4_24","ghost4_chand"])
print(f"匹配事件数: {len(df1h)}/{len(fwd)}")
for col,nm in [("fix24","A.传统固定24h"),("fix168","B.传统固定168h"),("ghost4_24","C.幽灵4h不浮盈即走+24h"),("ghost4_chand","D.幽灵4h+吊灯ATR(22,3.0)")]:
    x=df1h[col]
    print(f"  {nm:26s}: 均值={x.mean()*100:+.2f}% 中位={x.median()*100:+.2f}% 胜率={(x>0).mean()*100:.1f}% 左尾P10={x.quantile(0.1)*100:+.2f}% 右尾P90={x.quantile(0.9)*100:+.2f}% 累计168笔={x.sum()*100:+.1f}%")
