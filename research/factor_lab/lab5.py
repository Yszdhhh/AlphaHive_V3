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
ret7=close/close.shift(7)-1
ret14=close/close.shift(14)-1
ret30=close/close.shift(30)-1
rk=lambda x:x.where(elig).rank(axis=1,pct=True)

# 核心假设：单纯空高资金费率在疯牛会被强势突破币逼空；
# 如果加入「动量/趋势保护」：
# 方案1 (Carry + Trend/Breakout): 多「低资金费 + 近30日高点(dist_high_30d高)」，空「高资金费 + 远离30日高点(已经转弱但费率仍高/拥挤未出清)」
# 方案2 (Anti-Squeeze Carry): 在可交易池中剔除过去7天涨幅Top 15%的暴涨币不参与空头，按 -funding_7d 选多空，且每条腿按波动率倒数 (1/rvol_30d) 加权防止高波妖币主导！
# 方案3 (时序趋势 + 截面Carry 双擎组合): 50% 截面逆波加权 Carry + 50% 主流币(BTC/ETH/SOL/BNB等Top15流动币)时序趋势跟踪

rvol=F["rvol_30d"]
def run_custom(score, h=7, q=0.25, cost=0.0010, inv_vol=True, no_squeeze_short=False):
    fr=close.shift(-h)/close-1
    fc=fund[::-1].rolling(h,min_periods=1).sum()[::-1].shift(-1)
    rec=[]; prev_w=pd.Series(0.0, index=close.columns)
    for t in idx[::h]:
        m=elig.loc[t]&score.loc[t].notna()&fr.loc[t].notna()&rvol.loc[t].notna()
        if m.sum()<15: continue
        x=score.loc[t][m]
        k=max(3,int(len(x)*q))
        top=x.nlargest(k).index
        if no_squeeze_short:
            # 空头候选排除过去7天涨幅最高的20%或正在创30日新高的币
            r7_rk=ret7.loc[t][m].rank(pct=True)
            dh_rk=F["dist_high_30d"].loc[t][m].rank(pct=True)
            short_pool=x[(r7_rk<0.80)&(dh_rk<0.80)]
            bot=short_pool.nsmallest(k).index if len(short_pool)>=k else x.nsmallest(k).index
        else:
            bot=x.nsmallest(k).index
        w=pd.Series(0.0, index=close.columns)
        if inv_vol:
            wt=(1.0/rvol.loc[t][top].clip(lower=0.01)); wt=wt/wt.sum()*0.5
            wb=(1.0/rvol.loc[t][bot].clip(lower=0.01)); wb=wb/wb.sum()*0.5
        else:
            wt=pd.Series(0.5/len(top), index=top)
            wb=pd.Series(0.5/len(bot), index=bot)
        w.loc[top]=wt; w.loc[bot]=-wb
        to=(w-prev_w).abs().sum()
        prev_w=w
        gross=(w*fr.loc[t].fillna(0)).sum()
        carry=(-w*fc.loc[t].fillna(0)).sum()
        net=gross+carry-to*cost
        rec.append(dict(t=t,net=net,gross=gross,carry=carry,to=to,ppy=365/h))
    return pd.DataFrame(rec).set_index("t")

def rep(name, d):
    ppy=d.ppy.iloc[0]
    def s(sub):
        x=sub.net
        sr=x.mean()/x.std()*np.sqrt(ppy)
        t=x.mean()/(x.std()/np.sqrt(len(x)))
        eq=(1+x).cumprod(); dd=(eq/eq.cummax()-1).min()
        return f"均值{x.mean()*100:+.2f}% t={t:+.2f} SR={sr:+.2f} 胜率{(x>0).mean()*100:.0f}% MDD={dd*100:.1f}%"
    yrs=(d.net.groupby(d.index.year).sum()*100).round(1).to_dict()
    print(f"[{name}]\n  ALL: {s(d)}\n  IS(21-24): {s(d[d.index<=IS_END])}\n  OOS(25-26): {s(d[d.index>IS_END])}\n  逐年累计净%: {yrs}")

s_raw = -F["funding_7d"]
s_combo = rk(-F["funding_7d"]) + 0.5*rk(-F["funding_chg_7d"]) + 0.5*rk(F["dist_high_30d"]) + 0.5*rk(F["taker_imb_7d"])

rep("A. 基准: -funding_7d 等权多空(总仓位100%)", run_custom(s_raw, h=7, q=0.25, inv_vol=False, no_squeeze_short=False))
rep("B. 改进1: -funding_7d + 逆波动加权 + 防逼空过滤", run_custom(s_raw, h=7, q=0.25, inv_vol=True, no_squeeze_short=True))
rep("C. 改进2: 四因子合成(低费率+费率下降+近高点+主动买盘) + 逆波加权", run_custom(s_combo, h=7, q=0.25, inv_vol=True, no_squeeze_short=False))
rep("D. 改进2 (3日频 h=3d)", run_custom(s_combo, h=3, q=0.25, inv_vol=True, no_squeeze_short=False))
