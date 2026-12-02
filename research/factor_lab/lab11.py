import pandas as pd, numpy as np, os, warnings
warnings.filterwarnings("ignore")
OUT=r"G:\Quant test\tmp\factor_lab"
S=pd.read_pickle(os.path.join(OUT,"lab_state.pkl"))
F,elig,idx,close=S["F"],S["elig"],S["idx"],S["close"]
r1=close.pct_change().where(elig)
print("检查异常: max", np.nanmax(r1.values), "min", np.nanmin(r1.values))
bad=np.argwhere(np.abs(r1.values)>1.5)
print("异常>150% 数量:", len(bad), "示例:", [(str(idx[i].date()), close.columns[j], round(float(r1.values[i,j]),3)) for i,j in bad[:5]])
# 用中位数防单币爆炸
mr=r1.clip(-0.5,0.5).mean(axis=1)
uni=(1+mr.fillna(0)).cumprod()
d3=(1+mr).rolling(3).apply(np.prod,raw=True)-1; d3p=d3.shift(1)
above=(close>close.rolling(30).mean()).where(elig).sum(axis=1)/elig.sum(axis=1).replace(0,np.nan)
bc=above-above.shift(5)
sigA=(d3p.rolling(5).min()< -0.15)&(bc>0)&(d3>d3p)
ev=[];i=70;last=-99
while i<len(idx)-15:
    if bool(sigA.iloc[i]) and i-last>10:
        ev.append((idx[i], uni.iloc[i+14]/uni.iloc[i]-1, uni.iloc[i+7]/uni.iloc[i]-1, d3p.iloc[i])); last=i; i+=10
    else: i+=1
E=pd.DataFrame(ev,columns=["t","r14","r7","d3"]).set_index("t")
print("\n== Layer1 转换期崩盘抄底（clip±50% 等权，5日内跌>15%后反弹首日，持14天）==")
if len(E):
    print(f"  事件={len(E)} r14均值={E.r14.mean()*100:+.2f}% 中位={E.r14.median()*100:+.2f}% 胜率={(E.r14>0).mean()*100:.0f}% 最差={E.r14.min()*100:.1f}% | r7均值={E.r7.mean()*100:+.2f}% 胜率={(E.r7>0).mean()*100:.0f}%")
    print("  明细:", " ".join(f"{t.date()}:{v*100:+.0f}%" for t,v in E.r14.items()))
allr=(uni.shift(-14)/uni-1).dropna()
print(f"  基准(任意14天多头山寨等权): 均值={allr.mean()*100:+.2f}% 中位={allr.median()*100:+.2f}% 胜率={(allr>0).mean()*100:.0f}%")
