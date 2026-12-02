import pandas as pd, numpy as np, os, glob, warnings, json
warnings.filterwarnings("ignore")
ROOT=r"C:\Users\10639\Desktop\加密\binance_free_db"
OUT=r"G:\Quant test\tmp\factor_lab"
os.makedirs(OUT,exist_ok=True)
STABLE={"USDCUSDT","FDUSDUSDT","TUSDUSDT"}
cut=pd.Timestamp("2026-11-02",tz="UTC")
C,QV,TB,RV={}, {}, {}, {}
for f in glob.glob(os.path.join(ROOT,"raw_1h","klines","*.parquet")):
    s=os.path.basename(f)[:-8]
    if s in STABLE: continue
    d=pd.read_parquet(f,columns=["open_time","close","quote_volume","taker_buy_quote_vol"])
    d["t"]=pd.to_datetime(d.open_time,unit="ms",utc=True)
    if d.t.max()<cut: continue          # 排除周同步股票/商品代币
    d=d.drop_duplicates("t").set_index("t").sort_index()
    r=np.log(d.close).diff()
    day=d.index.floor("D")
    g=pd.DataFrame({"close":d.close,"qv":d.quote_volume,"tb":d.taker_buy_quote_vol,"r2":r**2},index=d.index).groupby(day)
    agg=g.agg(close=("close","last"),qv=("qv","sum"),tb=("tb","sum"),rv=("r2","sum"),n=("close","size"))
    agg=agg[agg.n>=20]
    C[s],QV[s],TB[s],RV[s]=agg.close,agg.qv,agg.tb,np.sqrt(agg.rv)
close=pd.DataFrame(C).sort_index(); qv=pd.DataFrame(QV).reindex(close.index); tb=pd.DataFrame(TB).reindex(close.index); rv=pd.DataFrame(RV).reindex(close.index)
close=close[close.index>=pd.Timestamp("2021-06-01",tz="UTC")]
idx=close.index; qv,tb,rv=qv.loc[idx],tb.loc[idx],rv.loc[idx]
# funding 日累计
FD={}
for s in close.columns:
    p=os.path.join(ROOT,"history","funding",s+".parquet")
    if not os.path.exists(p): continue
    f=pd.read_parquet(p); f["t"]=pd.to_datetime(f.fundingTime,unit="ms",utc=True).dt.floor("D")
    FD[s]=pd.to_numeric(f.fundingRate,errors="coerce").groupby(f.t).sum()
fund=pd.DataFrame(FD).reindex(idx)
print("symbols",close.shape[1],"days",len(idx),idx.min().date(),"->",idx.max().date())
ret1=close.pct_change()
btc=ret1["BTCUSDT"]
# ---- 因子（全部只用 ≤t 数据）----
F={}
F["rev_1d"]=-ret1
F["rev_3d"]=-(close/close.shift(3)-1)
F["rev_7d"]=-(close/close.shift(7)-1)
F["mom_30d_skip7"]=close.shift(7)/close.shift(30)-1
F["mom_90d_skip7"]=close.shift(7)/close.shift(90)-1
F["rvol_30d"]=rv.rolling(30,min_periods=20).mean()
cov=ret1.rolling(60,min_periods=40).cov(btc); var=btc.rolling(60,min_periods=40).var()
beta=cov.div(var,axis=0)
F["beta_60d"]=beta
resid=ret1.sub(beta.mul(btc,axis=0))
F["idio_vol_60d"]=resid.rolling(60,min_periods=40).std()
F["max_ret_30d"]=ret1.rolling(30,min_periods=20).max()
F["skew_60d"]=ret1.rolling(60,min_periods=40).skew()
imb=(2*tb/qv-1)
F["taker_imb_1d"]=imb
F["taker_imb_7d"]=(2*tb.rolling(7).sum()/qv.rolling(7).sum()-1)
z=lambda x:(x-x.rolling(90,min_periods=30).mean())/x.rolling(90,min_periods=30).std()
F["cvd_div_7d"]=z(F["taker_imb_7d"])-z(close/close.shift(7)-1)   # 买盘强但价格不涨
F["vol_shock_3d"]=np.log(qv.rolling(3).mean()/qv.rolling(30,min_periods=20).median())
F["amihud_30d"]=(ret1.abs()/qv).rolling(30,min_periods=20).mean()
F["dist_high_30d"]=close/close.rolling(30,min_periods=20).max()-1
F["funding_7d"]=fund.rolling(7,min_periods=5).sum()
F["funding_chg_7d"]=fund.rolling(7,min_periods=5).sum()-fund.shift(7).rolling(21,min_periods=10).sum()/3
F["funding_x_rev"]=(-fund.rolling(3,min_periods=2).sum()).rank(axis=1,pct=True)+F["rev_3d"].rank(axis=1,pct=True)
# ---- 可交易池：上市≥90天、30日成交中位≥$10M ----
age=close.notna().cumsum()
liq=qv.rolling(30,min_periods=20).median()
elig=(age>=90)&(liq>=1e7)&close.notna()
fwd1=close.shift(-1)/close-1
fwd7=close.shift(-7)/close-1
def ic_series(fac,fwd,step=1):
    out={}
    for t in idx[::step]:
        m=elig.loc[t]&fac.loc[t].notna()&fwd.loc[t].notna()
        if m.sum()<12: continue
        out[t]=fac.loc[t][m].rank().corr(fwd.loc[t][m].rank())
    return pd.Series(out)
def ls_series(fac,fwd,step=7,q=0.2):
    out={};prev=None;tos=[]
    for t in idx[::step]:
        m=elig.loc[t]&fac.loc[t].notna()&fwd.loc[t].notna()
        if m.sum()<15: continue
        x=fac.loc[t][m]; k=max(3,int(len(x)*q))
        top=x.nlargest(k).index; bot=x.nsmallest(k).index
        out[t]=fwd.loc[t][top].mean()-fwd.loc[t][bot].mean()
        cur=set(top)|set(bot)
        if prev is not None: tos.append(1-len(cur&prev)/len(cur))
        prev=cur
    return pd.Series(out), (np.mean(tos) if tos else np.nan)
IS_END=pd.Timestamp("2024-12-31",tz="UTC")
rows=[]
for name,fac in F.items():
    ic1=ic_series(fac,fwd1); ic7=ic_series(fac,fwd7,7)
    ls,to=ls_series(fac,fwd7)
    def tstat(x): x=x.dropna(); return x.mean()/(x.std()/np.sqrt(len(x))) if len(x)>5 else np.nan
    row={"factor":name,"IC1d":ic1.mean(),"t1d":tstat(ic1),"IC7d":ic7.mean(),"t7d":tstat(ic7),
         "IC7d_IS":ic7[ic7.index<=IS_END].mean(),"t7d_IS":tstat(ic7[ic7.index<=IS_END]),
         "IC7d_OOS":ic7[ic7.index>IS_END].mean(),"t7d_OOS":tstat(ic7[ic7.index>IS_END]),
         "LS7d_wk%":ls.mean()*100,"LS_t":tstat(ls),"LS_OOS_wk%":ls[ls.index>IS_END].mean()*100,"LS_OOS_t":tstat(ls[ls.index>IS_END]),"turnover":to}
    for y in [2022,2023,2024,2025,2026]:
        row[f"IC7d_{y}"]=ic7[ic7.index.year==y].mean()
    rows.append(row)
res=pd.DataFrame(rows).set_index("factor")
res.to_csv(os.path.join(OUT,"single_factor.csv"))
pd.set_option("display.width",250)
print(res[["IC1d","t1d","IC7d","t7d","t7d_IS","t7d_OOS","LS7d_wk%","LS_t","LS_OOS_wk%","LS_OOS_t","turnover"]].round(3).sort_values("t7d").to_string())
print(res[[f"IC7d_{y}" for y in [2022,2023,2024,2025,2026]]].round(3).to_string())
# 池规模
print("elig per day median by year:", elig.sum(axis=1).groupby(idx.year).median().to_dict())
# 保存给组合步骤
pd.to_pickle({"F":F,"elig":elig,"fwd7":fwd7,"fwd1":fwd1,"idx":idx,"close":close},os.path.join(OUT,"lab_state.pkl"))
