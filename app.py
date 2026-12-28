import streamlit as st
import requests
import pandas as pd
import numpy as np
from datetime import datetime
from zoneinfo import ZoneInfo

st.set_page_config(layout="wide")
SYMBOLS = {
 "GOLD-XAU": "XAU-USDT-SWAP",
 "US100": "US100-USDT-SWAP",
 "US30": "US30-USDT-SWAP",
 "BTCUSD": "BTC-USDT-SWAP",
 "ETHUSD": "ETH-USDT-SWAP",
}
TF = {"M1": "1m", "M5": "5m", "M15": "15m", "H1": "1H"}
c1, c2, c3 = st.columns([3, 1, 1])
symbol = c1.selectbox("Symbol", list(SYMBOLS))
tf = c2.selectbox("TF", ["M5", "M15", "H1"], index=1)
if c3.button("Refresh"):
 st.cache_data.clear()
 st.rerun()
code = SYMBOLS[symbol]
nowSA = datetime.now(ZoneInfo("Africa/Johannesburg"))

@st.cache_data(ttl=20, show_spinner=False)
def getData(inst, t):
 rows = []
 for ep in ["history-candles", "candles"]:
  url = "https://www.okx.com/api/v5/market/" + ep
  par = {"instId": inst, "bar": TF[t], "limit": "300"}
  r = requests.get(url, params=par, timeout=10).json()
  if r.get("data"):
   rows += r["data"]
 if not rows:
  raise ValueError("No OKX data")
 cols = ["time", "Open", "High", "Low", "Close"]
 cols += ["Volume", "a", "b", "c"]
 df = pd.DataFrame(rows, columns=cols)
 df = df.drop_duplicates("time", keep="last")
 df["time"] = pd.to_datetime(df["time"].astype(float),
                             unit="ms", utc=True)
 df = df.set_index("time").tz_convert("Africa/Johannesburg")
 for col in ["Open", "High", "Low", "Close", "Volume"]:
  df[col] = df[col].astype(float)
 return df[~df.index.duplicated(keep="last")].sort_index()

try:
 data = {t: getData(code, t) for t in TF}
except Exception as e:
 st.error("Data error: " + str(e))
 st.stop()

df = data[tf]
d15 = data["M15"]
h1 = data["H1"]
price = float(df["Close"].iloc[-1])
today = df.index[-1].date()
days = sorted(set(d15.index.date))
prev = days[-2] if len(days) > 1 else None
ema50 = float(h1["Close"].ewm(span=50).mean().iloc[-1])
tod = d15[d15.index.date == today]
if len(tod) < 10 and prev:
 tod = d15[d15.index.date == prev]
typical = (tod["High"] + tod["Low"] + tod["Close"]) / 3
vwap = float((typical * tod["Volume"]).sum() / tod["Volume"].sum())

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
 return [[label + " POC", float(centers[poc])],
         [label + " VAH", float(centers[b])],
         [label + " VAL", float(centers[a])]]

levels = levelsOf(d15[d15.index.date >= (prev or today)], "M15")
prevHigh = None
prevLow = None
if prev:
 yday = d15[d15.index.date == prev]
 prevHigh = float(yday["High"].max())
 prevLow = float(yday["Low"].min())
 levels.append(["PrevDay High", prevHigh])
 levels.append(["PrevDay Low", prevLow])
 for name, lev in levelsOf(yday, "PrevDay"):
  hit = tod["Low"] <= lev
  hit = hit & (tod["High"] >= lev)
  if not bool(hit.any()):
   levels.append([name + " NAKED", lev])
levels.append(["VWAP", vwap])
levels.append(["H1 EMA50", ema50])
valid = [x for x in levels if abs(price - x[1]) / price < .03]
poc = [x[1] for x in levels if x[0] == "M15 POC"]
pocPrice = poc[0] if poc else price

scoreBias = 0
scoreBias += 1 if price