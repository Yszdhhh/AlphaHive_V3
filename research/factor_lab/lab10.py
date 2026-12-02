import pandas as pd, numpy as np, os, glob, warnings
warnings.filterwarnings("ignore")
OUT=r"G:\Quant test\tmp\factor_lab"; ROOT=r"C:\Users\10639\Desktop\加密\binance_free_db"
S=pd.read_pickle(os.path.join(OUT,"lab_state.pkl"))
F,elig,idx,close=S["F"],S["elig"],S["idx"],S["close"]

# 1. 加载日度 High/Low 算 ATR14，检验交易员经验库的 3 条未测规则：
# (a) 海龟 20日突破 + EMA55 趋势过滤 + 低资金费
# (b) 幽灵出场（2天不浮盈即走）
# (c) 吊灯移动止盈（最高收盘 - 2.5*ATR14，不截断右尾）
high_d={}; low_d={}
for f in glob.glob(os.path.join(ROOT,"raw_1h","klines","*.parquet")):
    s=os.path.basename(f).replace(".parquet","")
    if s not in close.columns: continue
    df=pd.read_parquet(f,columns=["open_time","high","low","close"])
    t=pd.to_datetime(df.open_time,unit="ms",utc=True).dt.floor("D")
    high_d[s]=pd.to_numeric(df.high,errors="coerce").groupby(t).max()
    low_d[s]=pd.to_numeric(df.low,errors="coerce").groupby(t).min()
H=pd.DataFrame(high_d).reindex(idx); L=pd.DataFrame(low_d).reindex(idx)
tr=np.maximum(H-L, np.maximum((H-close.shift(1)).abs(), (L-close.shift(1)).abs()))
atr14=tr.rolling(14).mean()

ema55=close.ewm(span=55,adjust=False).mean()
donch20=close > close.shift(1).rolling(20).max()
med_f=F["funding_7d"].where(elig).median(axis=1)
trend_gate=(close > ema55) & (F["funding_7d"].lt(med_f, axis=0))
sig = elig & donch20 & trend_gate

# 基准：同期全池等权收益
uni_r1 = close.pct_change().where(elig).mean(axis=1)
uni_cum = (1+uni_r1.fillna(0)).cumprod()

COST_RT = 0.00166  # 217 校准的真实双边中位成本 16.6 bps
events=[]
c_arr=close.values; a_arr=atr14.values; sig_arr=sig.values; u_arr=uni_cum.values
for i in range(60, len(idx)-22):
    cols=np.where(sig_arr[i])[0]
    for j in cols:
        p0=c_arr[i,j]
        if not np.isfinite(p0) or p0<=0: continue
        r_fix7 = (c_arr[i+7,j]/p0 - 1) - (u_arr[i+7]/u_arr[i] - 1) - COST_RT
        if c_arr[i+2,j] <= p0:
            r_ghost = (c_arr[i+2,j]/p0 - 1) - (u_arr[i+2]/u_arr[i] - 1) - COST_RT
            r_chand = r_ghost; hold_c = 2
        else:
            r_ghost = (c_arr[i+7,j]/p0 - 1) - (u_arr[i+7]/u_arr[i] - 1) - COST_RT
            peak = max(p0, c_arr[i+1,j], c_arr[i+2,j])
            r_chand = (c_arr[i+21,j]/p0 - 1) - (u_arr[i+21]/u_arr[i] - 1) - COST_RT
            hold_c = 21
            for k in range(3, 22):
                peak = max(peak, c_arr[i+k,j])
                if c_arr[i+k,j] < peak - 2.5 * a_arr[i+k,j]:
                    r_chand = (c_arr[i+k,j]/p0 - 1) - (u_arr[i+k]/u_arr[i] - 1) - COST_RT
                    hold_c = k
                    break
        events.append((idx[i], r_fix7, r_ghost, r_chand, hold_c))

ev=pd.DataFrame(events,columns=["date","fix7_ex","ghost_ex","chand_ex","hold_c"])
print(f"== 1. 日线级「海龟20日突破+EMA55+低费率」超额收益 (总事件 n={len(ev)}，扣16.6bps，相对山寨等权超额) ==")
for col,name in [("fix7_ex","A.固定7天出场"),("ghost_ex","B.幽灵(2d不浮盈即走)+7天"),("chand_ex","C.幽灵(2d)+吊灯ATR止盈(≤21d)")]:
    wk=ev.groupby(pd.Grouper(key="date",freq="W"))[col].mean().dropna()
    wk_oos=wk[wk.index>"2024-12-31"]
    print(f"  {name:30s}: 单笔超额均值={ev[col].mean()*100:+.2f}% 中位={ev[col].median()*100:+.2f}% P90={ev[col].quantile(0.9)*100:+.1f}% P10={ev[col].quantile(0.1)*100:+.1f}% | 全期周均={wk.mean()*100:+.2f}% (t={wk.mean()/(wk.std()/np.sqrt(len(wk))):+.2f}) | OOS周均={wk_oos.mean()*100:+.2f}% (t={wk_oos.mean()/(wk_oos.std()/np.sqrt(len(wk_oos))):+.2f})")

# 2. 小时线级：把「幽灵 4h 不浮盈即走 + 吊灯 ATR(22,3.0) 出场」直接套在 V3 的 168 个前向事件上，看能否挽救或减亏
fwd=pd.read_csv(r"G:\Quant test\tmp\ahv3_shadow\reports\forward_replay_returns.csv")
fwd["ts"]=pd.to_datetime(fwd["event_time_utc"],utc=True)
kl_cache={}
rows_1h=[]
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
            kl_cache[s]=d.set_index("t")
        else: kl_cache[s]=None
    d=kl_cache[s]
    if d is None or r["ts"] not in d.index: continue
    loc=d.index.get_loc(r["ts"])
    if loc+168>=len(d): continue
    p0=d["close"].iloc[loc]
    r24=d["close"].iloc[loc+24]/p0 - 1 - COST_RT
    r168=d["close"].iloc[loc+168]/p0 - 1 - COST_RT
    # 幽灵 4h：4h收盘 <= p0 则直接走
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
print("\n== 2. V3 168个前向事件：传统固定持有 vs 幽灵4h+吊灯ATR(22,3.0) (扣16.6bps净收益) ==")
for col,nm in [("fix24","传统固定24h"),("fix168","传统固定168h"),("ghost4_24","幽灵4h不浮盈即走+24h"),("ghost4_chand","幽灵4h+吊灯ATR(22,3.0)")]:
    x=df1h[col]
    print(f"  {nm:26s}: 均值={x.mean()*100:+.2f}% 中位={x.median()*100:+.2f}% 胜率={(x>0).mean()*100:.1f}% 左尾P10={x.quantile(0.1)*100:+.2f}% 右尾P90={x.quantile(0.9)*100:+.2f}% 累计168笔={x.sum()*100:+.1f}%")
