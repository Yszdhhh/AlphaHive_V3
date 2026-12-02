import pandas as pd, numpy as np, os, warnings
warnings.filterwarnings("ignore")
OUT=r"G:\Quant test\tmp\factor_lab"
d=pd.read_csv(os.path.join(OUT,"funding_combo_weekly.csv"),index_col=0,parse_dates=True)
d["lev"]=1.0
worst=d.net.idxmin()
print("最差周",worst.date(),"%.1f%%"%(d.net.min()*100))
print(d.loc[worst-pd.Timedelta(days=21):worst+pd.Timedelta(days=7)].round(4).to_string())
print("\n净值路径(累计和):", (d.net.cumsum()*100).resample("QE").last().round(1).to_dict())
