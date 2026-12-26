import streamlit as st
import requests
import numpy as np
import pandas as pd
import json
import streamlit.components.v1 as components

st.set_page_config(layout="wide")
st.markdown(
 "<style>.stApp{background:#000;color:#fff}"
 "header{display:none}</style>",
 unsafe_allow_html=True)

SYMBOLS = {
 "US100 (OKX)": ("okx", "US100-USDT-SWAP"),
 "US30 (OKX)": ("okx", "US30-USDT-SWAP"),
 "GOLD-PAXG (Binance)": ("binance", "PAXGUSDT"),
 "BTCUSD (Binance)": ("binance", "BTCUSDT"),
 "ETHUSD (Binance)": ("binance", "ETHUSDT"),
}
TF = {"M1":"1m","M5":"5m","M15":"15m","H1":"1h"}

c1, c2, c3 = st.columns([4,2,1])
symbol = c1.selectbox("Symbol", list(SYMBOLS))
tf = c2.selectbox(
 "TF", ["M1","M5","M15","H1"], index=1)

with c3:
 st.write("")
 with st.popover("⋮"):
  show_book = st.checkbox("Order Book", True)
  show_ob = st.checkbox("Order Blocks", True)
  show_eng = st.checkbox("Valid Engulfing", True)
  show_m5 = st.checkbox("M5 levels", False)
  show_m15 = st.checkbox("M15 levels", True)
  show_h1 = st.checkbox("H1 levels", False)
  show_prev = st.checkbox("PrevDay", True)

source, code = SYMBOLS[symbol]

@st.cache_data(ttl=60, show_spinner=False)
def get_cached(source, code, t):
 if source == "binance":
  url = "https://data-api.binance.vision"
  url += "/api/v3/klines"
  p = {"symbol":code,
       "interval":TF[t], "limit":1000}
  d = requests.get(url, params=p,
                   timeout=10).json()
  cols = ["time","Open","High","Low",
          "Close","Volume","ct","qv",
          "tr","BuyVolume","bq","i"]
  df = pd.DataFrame(d, columns=cols)
 else:
  url = "https://www.okx.com"
  url += "/api/v5/market/candles"
  p = {"instId":code,
       "bar":TF[t], "limit":"300"}
  r = requests.get(url, params=p,
                   timeout=10).json()
  d = r["data"][::-1]
  cols = ["time","Open","High","Low",
          "Close","Volume","a","b","c"]
  df = pd.DataFrame(d, columns=cols)
  df["BuyVolume"] = (
      df["Volume"].astype(float) / 2)
 df["time"] = pd.to_datetime(
     df["time"].astype(float),
     unit="ms", utc=True)
 df = df.set_index("time")
 df = df.tz_convert("Africa/Johannesburg")
 for col in ["Open","High","Low",
             "Close","Volume","BuyVolume"]:
  df[col] = df[col].astype(float)
 df["SellVolume"] = (
     df["Volume"] - df["BuyVolume"])
 return df

def get(t):
 return get_cached(source, code, t)

def make_levels(df, label, bins=60):
 hist, edges = np.histogram(
     df["Close"], bins=bins,
     weights=df["Volume"])
 buy, _ = np.histogram(
     df["Close"], bins=bins,
     weights=df["BuyVolume"])
 centers = (edges[:-1] + edges[1:]) / 2
 poc = int(np.argmax(hist))
 lo = hi = poc
 vol = hist[poc]
 while vol < hist.sum() * 0.70:
  if lo <= 0 and hi >= bins - 1:
   break
  up = hist[hi+1] if hi < bins-1 else -1
  dn = hist[lo-1] if lo > 0 else -1
  if up >= dn:
   hi += 1
   vol += hist[hi]
  else:
   lo -= 1
   vol += hist[lo]

 def info(i, typ):
  sub = df[(df["Close"] >= edges[i]) &
           (df["Close"] <= edges[i+1])]
  if sub.empty:
   return None
  buy_pct = 50
  if hist[i]:
   buy_pct = buy[i] / hist[i] * 100
  return {
   "type": label + " " + typ,
   "price": float(centers[i]),
   "low": float(edges[i]),
   "high": float(edges[i+1]),
   "vol": float(hist[i]),
   "buy": float(buy_pct),
   "start": sub.index[0],
   "peak": sub["Volume"].idxmax(),
  }

 lv = [info(poc,"POC"),
       info(hi,"VAH"),
       info(lo,"VAL")]
 for i in range(1, bins-1):
  if hist[i] > hist[i-1]:
   if hist[i] > hist[i+1]:
    if hist[i] > hist.mean():
     lv.append(info(i,"HVN"))
  if hist[i] < hist[i-1]:
   if hist[i] < hist[i+1]:
    if hist[i] < hist.mean()*0.7:
     lv.append(info(i,"LVN"))

 keep = []
 for l in lv:
  if l and any(x in l["type"] for x in
               ["POC","VAH","VAL"]):
   keep.append(l)
 hvn = [l for l in lv
        if l and "HVN" in l["type"]]
 hvn = sorted(hvn,
        key=lambda x: x["vol"],
        reverse=True)[:3]
 lvn = [l for l in lv
        if l and "LVN" in l["type"]]
 lvn = sorted(lvn,
        key=lambda x: x["vol"])[:3]
 return keep + hvn + lvn

try:
 df = get(tf)
 d15 = get("M15")
except Exception as e:
 st.error("Data error: " + str(e))
 st.stop()

price = float(df["Close"].iloc[-1])
levels = []
checks = {"M5":show