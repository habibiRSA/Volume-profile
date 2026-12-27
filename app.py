import streamlit as st
import requests
import numpy as np
import pandas as pd
import json
import streamlit.components.v1 as components
U = chr(95)
toDatetime = getattr(pd, "to" + U + "datetime")
SYMBOLS = {
 "US100 (OKX)": ("okx","US100-USDT-SWAP"),
 "US30 (OKX)": ("okx","US30-USDT-SWAP"),
 "GOLD-PAXG (Binance)": ("binance","PAXGUSDT"),
 "BTCUSD (Binance)": ("binance","BTCUSDT"),
 "ETHUSD (Binance)": ("binance","ETHUSDT")}
TF = {"M1":"1m","M5":"5m","M15":"15m","H1":"1h"}
c1,c2,c3 = st.columns([4,2,1])
symbol = c1.selectbox("Symbol", list(SYMBOLS))
tf = c2.selectbox("TF", ["M1","M5","M15","H1"], index=1)
with c3:
 st.write("")
 with st.popover("Menu"):
  showBook = st.checkbox("Order Book", True)
  showBidWall = st.checkbox("BID wall on chart", True)
  showAskWall = st.checkbox("ASK wall on chart", True)
  showOb = st.checkbox("Order Blocks", True)
  showEng = st.checkbox("Valid Engulfing", True)
  showm1 = st.checkbox("M1 levels", False)
  showm5 = st.checkbox("M5 levels", False)
  showm15 = st.checkbox("M15 levels", True)
  showh1 = st.checkbox("H1 levels", False)
  showPrev = st.checkbox("PrevDay levels", True)
  showHvn = st.checkbox("HVN", True)
  showLvn = st.checkbox("LVN", True)
  showPoc = st.checkbox("POC", True)
  showVah = st.checkbox("VAH", True)
  showVal = st.checkbox("VAL", True)
source,code = SYMBOLS[symbol]

def getData(t):
 if source == "binance":
  url = "https://data-api.binance.vision/api/v3/klines"
  p = {"symbol":code,"interval":TF[t],"limit":1000}
  d = requests.get(url,params=p,timeout=10).json()
  cols = ["time","Open","High","Low","Close","Volume",
          "ct","qv","tr","BuyVolume","bq","i"]
  df = pd.DataFrame(d,columns=cols)
 else:
  url = "https://www.okx.com/api/v5/market/candles"
  p = {"instId":code,"bar":TF[t],"limit":"300"}
  r = requests.get(url,params=p,timeout=10).json()
  cols = ["time","Open","High","Low","Close","Volume",
          "a","b","c"]
  df = pd.DataFrame(r["data"][::-1],columns=cols)
  df["BuyVolume"] = df["Volume"].astype(float)/2
 df["time"] = toDatetime(df["time"].astype(float),
                         unit="ms",utc=True)
 df = getattr(df,"set"+U+"index")("time")
 df = getattr(df,"tz"+U+"convert")("Africa/Johannesburg")
 for col in ["Open","High","Low","Close","Volume","BuyVolume"]:
  df[col] = df[col].astype(float)
 df["SellVolume"] = df["Volume"] - df["BuyVolume"]
 return df

def makeLevels(df,label,bins=60):
 hist,edges = np.histogram(df["Close"],bins=bins,
                           weights=df["Volume"])
 buy,x = np.histogram(df["Close"],bins=bins,
                      weights=df["BuyVolume"])
 centers = (edges[:-1]+edges[1:])/2
 poc = int(np.argmax(hist)); lo = hi = poc; vol = hist[poc]
 while vol < hist.sum()*0.70 and (lo>0 or hi<bins-1):
  up = hist[hi+1] if hi<bins-1 else -1
  dn = hist[lo-1] if lo>0 else -1
  if up >= dn: hi += 1; vol += hist[hi]
  else: lo -= 1; vol += hist[lo]
 def info(i,typ):
  sub = df[(df["Close"]>=edges[i])&(df["Close"]<=edges[i+1])]
  if sub.empty: return None
  return {"type":label+" "+typ,"price":float(centers[i]),
   "low":float(edges[i]),"high":float(edges[i+1]),
   "vol":float(hist[i]),
   "buy":float(buy[i]/hist[i]*100 if hist[i] else 50),
   "start":sub.index[0],"peak":sub["Volume"].idxmax()}
 lv = [info(poc,"POC"),info(hi,"VAH"),info(lo,"VAL")]
 for i in range(1,bins-1):
  if hist[i]>hist[i-1] and hist[i]>hist[i+1] and hist[i]>hist.mean():
   lv.append(info(i,"HVN"))
  if hist[i]<hist[i-1] and hist[i]<hist[i+1] and hist[i]<hist.mean()*0.7:
   lv.append(info(i,"LVN"))
 keep = [l for l in lv if l and any(z in l["type"] for z in ["POC","VAH","VAL"])]
 keep += sorted([l for l in lv if l and "HVN" in l["type"]],
                key=lambda z:z["vol"],reverse=True)[:3]
 keep += sorted([l for l in lv if l and "LVN" in l["type"]],
                key=lambda z:z["vol"])[:3]
 return keep

try:
 data = {}
 for t in ["M1","M5","M15","H1"]:
  data[t] = getData(t)
except Exception as e:
 st.error("Data error: "+str(e)); st.stop()
df = data