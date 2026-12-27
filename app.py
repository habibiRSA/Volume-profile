import streamlit as st
import requests
import numpy as np
import pandas as pd
import json
import io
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
source,code = SYMBOLS[symbol]
isGold = "GOLD" in symbol

def getData(t):
 if source=="binance":
  d = requests.get("https://data-api.binance.vision/api/v3/klines",
   params={"symbol":code,"interval":TF[t],"limit":1000},
   timeout=10).json()
  cols=["time","Open","High","Low","Close","Volume",
        "ct","qv","tr","BuyVolume","bq","i"]
  df=pd.DataFrame(d,columns=cols)
 else:
  r=requests.get("https://www.okx.com/api/v5/market/candles",
   params={"instId":code,"bar":TFOKX[t],"limit":"300"},
   timeout=10).json()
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
  return None,None

@st.cache_data(ttl=300,show_spinner=False)
def goldData():
 g={"dxy":None,"dxyChg":0,"xau":None,
    "yield10":None,"silverChg":0}
 o,c=stooq("^dxy")
 if c: g["dxy"]=c; g["dxyChg"]=(c-o)/o*100 if o else 0
 o,c=stooq("xauusd")
 if c: g["xau"]=c
 o,c=stooq("xagusd")
 if c and o: g["silverChg"]=(c-o)/o*100
 try:
  txt=requests.get(
   "https://fred.stlouisfed.org/graph/fredgraph.csv",
   params={"id":"DGS10"},timeout=8).text
  d=pd.read_csv(io.StringIO(txt))
  vals=pd.to_numeric(d.iloc[:,1],errors="coerce").dropna()
  if len(vals): g["yield10"]=float(vals.iloc[-1])
 except Exception:
  pass
 return g

try:
 data={t:getData(t) for t in TF}
except Exception as e:
 st.error("Data error: "+str(e)); st.stop()
df=data[tf]; d15=data["M15"]
price=float(df["Close"].iloc[-1])
nowHour=df.index[-1].hour
today=df.index[-1].date()
days=sorted(set(d15.index.date))
prev=days[-2] if len(days)>=2 else None
levels=levelsOf