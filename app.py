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
 df["Sell