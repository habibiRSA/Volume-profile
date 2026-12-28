import streamlit as st
import requests
import numpy as np
import pandas as pd
import json
import io
import re
import statistics
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import streamlit.components.v1 as components

st.set_page_config(layout="wide")
css = "<style>.block-container{padding:.5rem}</style>"
st.markdown(css, unsafe_allow_html=True)

SYMBOLS = {
 "BTCUSD": ("BTC-USDT-SWAP", "BTCUSDT"),
 "ETHUSD": ("ETH-USDT-SWAP", "ETHUSDT"),
 "GOLD-XAU": ("XAU-USDT-SWAP", "XAUUSDT"),
 "GOLD-PAXG": ("PAXG-USDT", "PAXGUSDT"),
 "US100": ("US100-USDT-SWAP", ""),
 "US30": ("US30-USDT-SWAP", ""),
}
TFOKX = {"M5": "5m", "M15": "15m", "H1": "1H"}

c1, c2, c3 = st.columns([3, 1, 1])
symbol = c1.selectbox("Symbol", list(SYMBOLS), index=2)
tf = c2.selectbox("TF", ["M5", "M15", "H1"], index=1)
refresh = c3.button("Refresh")

with st.popover("Menu"):
 showBook = st.checkbox("Order Book", False)
 showWall = st.checkbox("Walls", True)
 showLiq = st.checkbox("Liquidation + Whale", True)
 onlyLikely = st.checkbox("Only likely OB", True)
 showGex = st.checkbox("GEX Bias", True)
 showVP = st.checkbox("VP Visible", True)
 showFixedVP = st.checkbox("VP Fixed Today", True)

code, bybitCode = SYMBOLS[symbol]
isGold = "GOLD" in symbol
nowSA = datetime.now(ZoneInfo("Africa/Johannesburg"))

def money(x):
 if abs(x) >= 1e9:
  return "$" + format(x / 1e9, "+.2f") + "B"
 return "$" + format(x / 1e6, "+.0f") + "M"

def fmt(x, dec=2):
 return format(x, ",." + str(dec) + "f")

@st.cache_data(ttl=20, show_spinner=False)
def getData(code, t):
 rows = []
 for ep in ["history-candles", "candles"]:
  url = "https://www.okx.com/api/v5/market/" + ep
  par = {"instId": code, "bar": TFOKX[t], "limit": "300"}
  r = requests.get(url, params=par, timeout=10).json()
  if r.get("data"):
   rows += r["data"]
 if not rows:
  raise ValueError("OKX no data for " + code)
 cols = ["time", "Open", "High", "Low", "Close",
         "Volume", "a", "b", "c"]
 df = pd.DataFrame(rows, columns=cols)
 df = df.drop_duplicates("time", keep="last")
 vol = df["Volume"].astype(float)
 rng = df["High"].astype(float) - df["Low"].astype(float)
 rng = rng.replace(0, 1)
 close = df["Close"].astype(float)
 low = df["Low"].astype(float)
 ratio = ((close - low) / rng).clip(.05, .95)
 df["BuyVolume"] = vol * ratio
 df["time"] = pd.to_datetime(
  df["time"].astype(float), unit="ms", utc=True)
 df = df.set_index("time")
 df = df.tz_convert("Africa/Johannesburg")
 for col in ["Open", "High", "Low", "Close",
             "Volume", "BuyVolume"]:
  df[col] = df[col].astype(float)
 df["SellVolume"] = df["Volume"] - df["BuyVolume"]
 df = df[~df.index.duplicated(keep="last")]
 return df.sort_index()

if refresh:
 getData.clear()
 st.rerun()

def levelsOf(frame, label):
 if len(frame) < 5:
  return []
 lo = float(frame["Low"].min())
 hi = float(frame["High"].max())
 if hi <= lo:
  return []
 bins = 60
 step = (hi - lo) / bins
 hist = np.zeros(bins)
 for _, r in frame.iterrows():
  a = max(0, int((r["Low"] - lo) / step))
  b = min(bins - 1, int((r["High"] - lo) / step))
  if b >= a:
   hist[a:b+1] += r["Volume"] / (b - a + 1)
 centers = lo + step * (np.arange(bins) + .5)
 poc = int(np.argmax(hist))
 a = b = poc
 vol = hist[poc]
 while vol < hist.sum() * .7 and (a > 0 or b < bins - 1):
  up = hist[b+1] if b < bins - 1 else -1
  dn = hist[a-1] if a > 0 else -1
  if up >= dn:
   b += 1
   vol += hist[b]
  else:
   a -= 1
   vol += hist[a]
 return [
  {"type": label + " POC", "price": float(centers[poc])},
  {"type": label + " VAH", "price": float(centers[b])},
  {"type": label + " VAL", "price": float(centers[a])},
 ]

def profileOf(frame, bins=40):
 if len(frame) == 0:
  return []
 lo = float(frame["Low"].min())
 hi = float(frame["High"].max())
 if hi <= lo:
  return []
 step = (hi - lo) / bins
 buy = np.zeros(bins)
 sell = np.zeros(bins)
 for _, r in frame.iterrows():
  a = max(0, int((r["Low"] - lo) / step))
  b = min(bins - 1, int((r["High"] - lo) / step))
  if b < a:
   continue
  buy[a:b+1] += r["BuyVolume"] / (b - a + 1)
  sell[a:b+1] += r["SellVolume"] / (b - a + 1)
 total = buy + sell
 poc = int(np.argmax(total))
 out = []
 for i in range(bins):
  if total[i] > 0:
   out.append({
    "price": float(lo + step * (i + .5)),
    "buy": float(buy[i]),
    "sell": float(sell[i]),
    "poc": i == poc,
   })
 return out

@st.cache_data(ttl=300, show