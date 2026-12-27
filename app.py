import streamlit as st
import requests
import numpy as np
import pandas as pd
import json
import io
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import streamlit.components.v1 as components
st.set_page_config(layout="wide")
st.markdown("""<style>
.block-container{padding:0.5rem 0.5rem}
div[data-testid="stDataFrame"]{font-size:12px}
</style>""",unsafe_allow_html=True)
U = chr(95)
toDatetime = getattr(pd,"to"+U+"datetime")
SYMBOLS = {
 "BTCUSD":("binance","BTCUSDT"),
 "ETHUSD":("binance","ETHUSDT"),
 "GOLD-PAXG":("binance","PAXGUSDT"),
 "US100":("okx","US100-USDT-SWAP"),
 "US30":("okx","US30-USDT-SWAP")}
TF = {"M5":"5m","M15":"15m","H1":"1h"}
TFOKX = {"M5":"5m","M15":"15m","H1":"1H"}
c1,c2 = st.columns([3,1])
symbol = c1.selectbox("Symbol",list(SYMBOLS))
tf = c2.selectbox("TF",["M5","M15","H1"],index=0)
with st.popover("Menu"):
 showBook = st.checkbox("Order Book",False)
 showWall = st.checkbox("Walls + Absorption",True)
 showLiq = st.checkbox("Liquidation + Whale bubble",True)
 onlyLikely = st.checkbox("Only likely tap OB",True)
 showGex = st.checkbox("GEX Graph",True)
 showVP = st.checkbox("Volume Profile Visible Range",True)
 showFixedVP = st.checkbox("Volume Profile Fixed Range Today",True)
source,code = SYMBOLS[symbol]
isGold = "GOLD" in symbol
tfSec={"M5":300,"M15":900,"H1":3600}[tf]

def money(x):
 if abs(x)>=1e9: return f"${x/1e9:+.2f}B"
 return f"${x/1e6:+.0f}M"

def getData(t):
 if source=="binance":
  d = requests.get("https://data-api.binance.vision/api/v3/klines",
   params={"symbol":code,"interval":TF[t],"limit":1000},
   timeout=10).json()
  if not isinstance(d,list) or not d:
   raise ValueError("Binance no data "+str(d)[:120])
  cols=["time","Open","High","Low","Close","Volume",
        "ct","qv","tr","BuyVolume","bq","i"]
  df=pd.DataFrame(d,columns=cols)
 else:
  r=requests.get("https://www.okx.com/api/v5/market/candles",
   params={"instId":code,"bar":TFOKX[t],"limit":"300"},
   timeout=10).json()
  if not r.get("data"):
   raise ValueError("OKX no data "+str(r)[:120])
  cols=["time","Open","High","Low","Close","Volume","a","b","c"]
  df=pd.DataFrame(r["data"][::-1],columns=cols)
  vol=df["Volume"].astype(float)
  rng=(df["High"].astype(float)-df["Low"].astype(float)).replace(0,1)
  buyFrac=((df["Close"].astype(float)-df["Low"].astype(float))/rng).clip(0.05,0.95)
  df["BuyVolume"]=vol*buyFrac
 df["time"]=toDatetime(df["time"].astype(float),unit="ms",utc=True)
 df=getattr(df,"set"+U+"index")("time")
 df=getattr(df,"tz"+U+"convert")("Africa/Johannesburg")
 for col in ["Open","High","Low","Close","Volume","BuyVolume"]:
  df[col]=df[col].astype(float)
 df["SellVolume"]=df["Volume"]-df["BuyVolume"]
 df["Delta"]=df["BuyVolume"]-df["SellVolume"]
 return df[~df.index.duplicated(keep="last")].sort_index()

def levelsOf(frame,label):
 hist,edges=np.histogram(frame["Close"],bins=60,
                         weights=frame["Volume"])
 centers=(edges[:-1]+edges[1:])/2
 poc=int(np.argmax(hist)); lo=hi=poc; vol=hist[poc]
 while vol<hist.sum()*0.70 and (lo>0 or hi<59):
  up=hist[hi+1] if hi<59 else -1
  dn=hist[lo-1] if lo>0 else -1
  if up>=dn: hi+=1; vol+=hist[hi]
  else: lo-=1; vol+=hist[lo]
 return [{"type":label+" POC","price":float(centers[poc])},
         {"type":label+" VAH","price":float(centers[hi])},
         {"type":label+" VAL","price":float(centers[lo])}]

def profileOf(frame,bins=40):
 if len(frame)==0: return []
 lo=float(frame["Low"].min()); hi=float(frame["High"].max())
 if hi<=lo: return []
 step=(hi-lo)/bins
 buy=[0.0]*bins; sell=[0.0]*bins
 for _,r in frame.iterrows():
  tp=(r["High"]+r["Low"]+r["Close"])/3
  idx=int((tp-lo)/step)
  idx=max(0,min(bins-1,idx))
  buy[idx]+=float(r["BuyVolume"])
  sell[idx]+=float(r["SellVolume"])
 total=[buy[i]+sell[i] for i in range(bins)]
 poc=int(max(range(bins),key=lambda i:total[i]))
 out=[]
 for i in range(bins):
  if total[i]<=0: continue
  out.append({"price":lo+step*(i+0.5),
   "buy":buy[i],"sell":sell[i],"poc":i==poc})
 return out

@st.cache_data(ttl=300,show_spinner=False)
def stooq(sym):
 try:
  r=requests.get("https://stooq.com/q/l/",
   params={"s":sym,"f":"sd2t2ohlcv","h":"","e":"csv"},
   timeout=8)
  d=pd.read_csv(io.StringIO(r.text))
  row=d.iloc[0]
  return float(row["Open"]),float(row["Close"])
 except Exception: