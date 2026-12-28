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
 df = df.set_index("time")
 df = df.tz_convert("Africa/Johannesburg")
 for col in ["Open", "High", "Low", "Close", "Volume"]:
  df[col] = df[col].astype(float)
 df = df[~df.index.duplicated(keep="last")]
 return df.sort_index()

try:
 data = {}
 for t in TF:
  data[t] = getData(code, t)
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

bias = "NEUTRAL"
if price > ema50 and price > vwap:
 bias = "BULLISH"
if price < ema50 and price < vwap:
 bias = "BEARISH"

st.title(symbol + " " + format(price, ",.2f") + " " + bias)
st.caption("EMA50 " + format(ema50, ",.2f"))
st.caption("VWAP " + format(vwap, ",.2f"))
st.caption(nowSA.strftime("%Y-%m-%d %H:%M:%S") + " SAST")
st.line_chart(df.tail(120)["Close"])

def scanOB(frame, label):
 out = []
 view = frame.copy()
 view["Body"] = (view["Close"] - view["Open"]).abs()
 avg = view["Body"].rolling(20).mean()
 avgVol = view["Volume"].rolling(20).mean()
 for i in range(22, len(view)):
  if view.index[i].date() != today:
   continue
  p = view.iloc[i-1]
  c = view.iloc[i]
  if pd.isna(avg.iloc[i]) or pd.isna(avgVol.iloc[i]):
   continue
  ratio = c["Volume"] / p["Volume"] if p["Volume"] else 0
  bull = p["Close"] < p["Open"] and c["Close"] > c["Open"]
  bull = bull and c["Body"] > avg.iloc[i] * 1.5
  bull = bull and c["Close"] > p["High"]
  bear = p["Close"] > p["Open"] and c["Close"] < c["Open"]
  bear = bear and c["Body"] > avg.iloc[i] * 1.5
  bear = bear and c["Close"] < p["Low"]
  if not bull and not bear:
   continue
  if ratio <= 1 or c["Volume"] <= avgVol.iloc[i]:
   continue
  prior = view.iloc[i-23:i-3]
  recent = view.iloc[i-4:i]
  sweep = False
  if bull and float(recent["Low"].min()) < float(prior["Low"].min()):
   sweep = c["Close"] > float(prior["Low"].min())
  if bear and float(recent["High"].max()) > float(prior["High"].max()):
   sweep = c["Close"] < float(prior["High"].max())
  swing = view.iloc[i-11:i-1]
  if bull:
   mss = c["Close"] > float(swing["High"].max())
  else:
   mss = c["Close"] < float(swing["Low"].min())
  score = 0
  score += 25 if sweep else 0
  score += 20 if mss else 0
  score += 15 if ratio >= 2 else 10 if ratio >= 1.3 else 4
  direction = "BULLISH" if bull else "BEARISH"
  score += 10 if bias == direction else 0
  entry = (float(p["High"]) + float(p["Low"])) / 2
  sl = float(p["Low"]) if bull else float(p["High"])
  tp = entry + 2 * abs(entry - sl) if bull else entry - 2 * abs(sl - entry)
  out.append([label, direction, view.index[i-1].strftime("%H:%M"),
              score, "SWEEP" if sweep else "NO SWEEP",
              "MSS" if mss else "NO MSS",
              round(float(ratio), 2), round(entry, 2),
              round(sl, 2), round(tp, 2)])
 return out

rows = []
for t in ["M5", "M15", "H1"]:
 rows += scanOB(data[t], t)
rows = sorted(rows, key=lambda x: x[3], reverse=True)

st.subheader("OB Scan")
if rows:
 cols = ["TF", "Dir", "Time", "Score", "Sweep", "MSS",
         "Ratio", "Entry", "SL", "TP 2R"]
 st.dataframe(pd.DataFrame(rows[:10], columns=cols),
              use_container_width=True)
else:
 st.write("No OB today")

def isEngulf(p, c, direction):
 if direction == "BEARISH":
  ok = p["Close"] > p["Open"] and c["Close"] < c["Open"]
  ok = ok and c["Open"] >= p["Close"]
  ok = ok and c["Close"] <= p["Open"]
  return bool(ok)
 ok = p["Close"] < p["Open"] and c["Close"] > c["Open"]
 ok = ok and c["Open"] <= p["Close"]
 ok = ok and c["Close"] >= p["Open"]
 return bool(ok)

st.subheader("Engulfing Retest")
erows = []
zones = []
for i in range(max(1, len(h1) - 72), len(h1)):
 p = h1.iloc[i-1]
 c = h1.iloc[i]
 for direction in ["BEARISH", "BULLISH"]:
  if isEngulf(p, c, direction):
   zones.append([direction, h1.index[i],
                 float(c["High"]), float(c["Low"])])
m5 = data["M5"]
m1 = data["M1"]
for direction, ztime, zhigh, zlow in zones:
 view = m5[m5.index > ztime]
 view = view[view.index.date == today]
 for i in range(1, len(view)):
  p = view.iloc[i-1]
  c = view.iloc[i]
  if not isEngulf(p, c, direction):
   continue
  entry = (float(c["Open"]) + float(c["Close"])) / 2
  if entry < zlow or entry > zhigh:
   continue
  m1view = m1[m1.index <= view.index[i]].tail(45)
  mss = False
  for j in range(10, len(m1view)):
   swing = m1view.iloc[j-10:j]
   close = float(m1view.iloc[j]["Close"])
   if direction == "BEARISH" and close < float(swing["Low"].min()):
    mss = True
   if direction == "BULLISH" and close > float(swing["High"].max()):
    mss = True
  if not mss:
   continue
  if direction == "BEARISH":
   sl = float(c["High"])
   tp = entry - 3 * (sl - entry)
   side = "SELL"
  else:
   sl = float(c["Low"])
   tp = entry + 3 * (entry - sl)
   side = "BUY"
  erows.append([side, view.index[i].strftime("%H:%M"),
                round(entry, 2), round(sl, 2), round(tp, 2), "1:3"])
if erows:
 cols = ["Signal", "M5 Time", "Entry", "SL", "TP", "RR"]
 st.dataframe(pd.DataFrame(erows[:5], columns=cols),
              use_container_width=True)
else:
 st.write("No engulfing setup today")