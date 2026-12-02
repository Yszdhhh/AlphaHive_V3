import pandas as pd, numpy as np, os, glob, warnings
warnings.filterwarnings("ignore")
OUT=r"G:\Quant test\tmp\factor_lab"; ROOT=r"C:\Users\10639\Desktop\加密\binance_free_db"
S=pd.read_pickle(os.path.join(OUT,"lab_state.pkl")); F,elig,idx,close=S["F"],S["elig"],S["idx"],S["close"]
r1=close.pct_change().where(elig); mr=r1.clip(-0.5,0.5).mean(axis=1)
uni=(1+mr.fillna(0)).cumprod()
m7=(1+mr).rolling(7).apply(np.prod,raw=True)-1
m21=(1+mr).rolling(21).apply(np.prod,raw=True)-1
# 分层：7d深跌(<-25%) 或 21d深跌(<-25%) → 崩盘后抄底（高风险）；7d反弹(>15%) 或 21d反弹(>15%) → 追涨（FOMO）；其余 ——
crash = (m7<-0.25)|(m21<-0.25)
rally = (m7>0.15)|(m21>0.15)
print("== 市场状态分层 → 未来14天山寨等权（验证是否与 E21/E19 同源：崩盘后反弹 vs 追涨）==")
for nm,m in [("崩盘后(7d或21d<-25%)",crash),("追涨(7d或21d>+15%)",rally),("中间态",~(crash|rally))]:
    fr=(uni.shift(-14)/uni-1)[m&m.notna()].dropna()
    print(f"  {nm:22s}: n={len(fr):4d} 均值={fr.mean()*100:+.2f}% 中位={fr.median()*100:+.2f}% 胜率={(fr>0).mean()*100:.0f}% 最差={fr.min()*100:.0f}%")
# 按年份看稳定性
print("\n== 崩盘后抄底 逐年 ==")
fr=(uni.shift(-14)/uni-1)[crash&crash.notna()].dropna()
print(fr.groupby(fr.index.year).agg(n="size",mean=lambda x:x.mean()*100,med=lambda x:x.median()*100).round(2).to_string())
