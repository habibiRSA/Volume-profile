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
TFOKX = {"M1":"1m","M5":"5m","M15":"15m","H1":"1H"}
c1,c2,c3 = st.columns([4,2,1])
symbol = c1.selectbox("Symbol", list(SYMBOLS))
tf = c2.selectbox("TF", ["M1","M5","M15","H1"], index=1)
with c3:
 st.write("")
 with st.popover("Menu"):
  showBook = st.checkbox("Order Book", True)
  showBidWall = st.checkbox("BID wall on chart", True)
  showAskWall = st.checkbox("ASK wall on chart", True)
  showBubble = st.checkbox("Absorption bubble", True)
  onlyLikely = st.checkbox("Only likely tap OB", False)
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
  p = {"instId":code,"bar":TFOKX[t],"limit":"300"}
  r = requests.get(url,params=p,timeout=10).json()
  cols = ["time","Open","High","Low","Close","Volume",
          "a","b","c"]
  df = pd.DataFrame(r["data"][::-1],columns=cols)
  df["BuyVolume"] = df["Volume"].astype(float)/2
 df["time"] = toDatetime(df["time"].astype(float),
                         unit