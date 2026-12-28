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
TFOKX = {"M1": "1m", "M5": "5m", "M15": "15m", "H1": "1H"}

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

def fmt(x):
 return format(x, ",.2f")

@st.cache_data(ttl=20, show_spinner=False)
def getData(inst, t):
 rows = []
 for ep in ["history-candles", "candles"]:
  url = "https://www.okx.com/api/v5/market/" + ep
  par = {"instId": inst, "bar": TFOKX[t], "limit": "300"}
  r = requests.get(url, params=par, timeout=10).json()
  if r.get("data"):
   rows += r["data"]
 if not rows:
  raise ValueError("OKX no data " + inst)
 cols = ["time", "Open", "High", "Low", "Close"]
 cols += ["Volume", "a", "b", "c"]
 df = pd.DataFrame(rows, columns=cols)
 df = df.drop_duplicates("time", keep="last")
 vol = df["Volume"].astype(float)
 rng = df["High"].astype(float) - df["Low"].astype(float)
 rng = rng.replace(0, 1)
 close = df["Close"].astype(float)
 low = df["Low"].astype(float)
 df["BuyVolume"] = vol * ((close - low) / rng).clip(.05, .95)
 df["time"] = pd.to_datetime(df["time"].astype(float),
                             unit="ms", utc=True)
 df = df.set_index("time")
 df = df.tz_convert("Africa/Johannesburg")
 for col in ["Open", "High", "Low", "Close", "Volume"]:
  df[col] = df[col].astype(float)
 df["BuyVolume"] = df["BuyVolume"].astype(float)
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
 a = poc
 b = poc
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
 out = []
 out.append({"type": label + " POC", "price": float(centers[poc])})
 out.append({"type": label + " VAH", "price": float(centers[b])})
 out.append({"type": label + " VAL", "price": float(centers[a])})
 return out

def profileOf(frame):
 if len(frame) == 0:
  return []
 lo = float(frame["Low"].min())
 hi = float(frame["High"].max())
 if hi <= lo:
  return []
 bins = 40
 step = (hi - lo) / bins
 buy = np.zeros(bins)
 sell = np.zeros(bins)
 for _, r in frame.iterrows():
  a = max(0, int((r["Low"] - lo) / step))
  b = min(bins - 1, int((r["High"] - lo) / step))
  if b >= a:
   buy[a:b+1] += r["BuyVolume"] / (b - a + 1)
   sell[a:b+1] += r["SellVolume"] / (b - a + 1)
 total = buy + sell
 poc = int(np.argmax(total))
 out = []
 for i in range(bins):
  if total[i] > 0:
   item = {"price": float(lo + step * (i + .5))}
   item["buy"] = float(buy[i])
   item["sell"] = float(sell[i])
   item["poc"] = i == poc
   out.append(item)
 return out

@st.cache_data(ttl=300, show_spinner=False)
def stooq(sym):
 try:
  url = "https://stooq.com/q/l/"
  par = {"s": sym, "f": "sd2t2ohlcv", "h": "", "e": "csv"}
  r = requests.get(url, params=par, timeout=8)
  row = pd.read_csv(io.StringIO(r.text)).iloc[0]
  return float(row["Open"]), float(row["Close"])
 except Exception:
  return None, None

@st.cache_data(ttl=300, show_spinner=False)
def goldData():
 g = {"dxy": None, "dxyChg": 0, "xau": None}
 g["yield10"] = None
 g["silverChg"] = 0
 o, c = stooq("^dxy")
 if c:
  g["dxy"] = c
  g["dxyChg"] = (c - o) / o * 100 if o else 0
 o, c = stooq("xauusd")
 if c:
  g["xau"] = c
 o, c = stooq("xagusd")
 if c and o:
  g["silverChg"] = (c - o) / o * 100
 try:
  url = "https://fred.stlouisfed.org/graph/fredgraph.csv"
  txt = requests.get(url, params={"id": "DGS10"}, timeout=8).text
  vals = pd.read_csv(io.StringIO(txt)).iloc[:, 1]
  vals = pd.to_numeric(vals, errors="coerce").dropna()
  if len(vals):
   g["yield10"] = float(vals.iloc[-1])
 except Exception:
  pass
 return g

@st.cache_data(ttl=600, show_spinner=False)
def getGEX(ticker):
 try:
  url = "https://cdn.cboe.com/api/global/"
  url += "delayed_quotes/options/" + ticker + ".json"
  head = {"User-Agent": "Mozilla/5.0"}
  d = requests.get(url, timeout=15, headers=head).json()
  d = d["data"]
  spot = float(d["current_price"])
  today = datetime.now(ZoneInfo("America/New_York")).date()
  parsed = []
  for o in d["options"]:
   m = re.search(r"(\d{6})([CP])(\d{8})$", o["option"])
   if m:
    exp = datetime.strptime(m.group(1), "%y%m%d").date()
    strike = int(m.group(3)) / 1000
    parsed.append((exp, m.group(2), strike, o))
  oi = {}
  for exp, typ, strike, o in parsed:
   if today <= exp <= today + timedelta(days=21):
    oi[exp] = oi.get(exp, 0) + float(o.get("open_interest") or 0)
  if not oi:
   return None
  want = max(oi, key=lambda k: oi[k])
  callBy = {}
  putBy = {}
  for exp, typ, strike, o in parsed:
   if exp != want or abs(strike - spot) / spot > .04:
    continue
   gamma = float(o.get("gamma") or 0)
   oiv = float(o.get("open_interest") or 0)
   if gamma <= 0 or oiv <= 0:
    continue
   book = callBy if typ == "C" else putBy
   val = gamma * oiv * 100 * spot * spot * .01
   book[strike] = book.get(strike, 0) + val
  if not callBy or not putBy:
   return None
  callTot = sum(callBy.values())
  putTot = sum(putBy.values())
  dominant = "PUT" if putTot > callTot else "CALL"
  ratio = max(callTot, putTot) / max(min(callTot, putTot), 1)
  out = {"spot": spot, "callTot": callTot, "putTot": putTot}
  out["balance"] = callTot - putTot
  out["dominant"] = dominant
  out["ratio"] = ratio
  out["callBy"] = callBy
  out["putBy"] = putBy
  out["expiry"] = str(want)
  return out
 except Exception:
  return None

@st.cache_data(ttl=60, show_spinner=False)
def getPos(inst, bybit):
 pos = {"funding": 0, "longPct": 50, "taker": 1}
 pos["oiUsd"] = 0
 pos["oiChg"] = 0
 pos["fundOkx"] = 0
 pos["fundBybit"] = 0
 pos["crowd"] = 0
 ccy = inst.split("-")[0]
 try:
  url = "https://www.okx.com/api/v5/public/funding-rate"
  r = requests.get(url, params={"instId": inst}, timeout=8).json()
  if r.get("data"):
   pos["fundOkx"] = float(r["data"][0]["fundingRate"]) * 100
   pos["funding"] = pos["fundOkx"]
 except Exception:
  pass
 try:
  url = "https://www.okx.com/api/v5/public/open-interest"
  par = {"instType": "SWAP", "instId": inst}
  r = requests.get(url, params=par, timeout=8).json()
  if r.get("data"):
   pos["oiUsd"] = float(r["data"][0].get("oiUsd") or 0)
 except Exception:
  pass
 try:
  url = "https://www.okx.com/api/v5/rubik/stat/"
  url += "contracts/open-interest-history"
  par = {"ccy": ccy, "period": "5m"}
  r = requests.get(url, params=par, timeout=8).json()
  if r.get("data") and len(r["data"]) >= 12:
   new = float(r["data"][0][1])
   old = float(r["data"][11][1])
   if old:
    pos["oiChg"] = (new - old) / old * 100
 except Exception:
  pass
 try:
  url = "https://www.okx.com/api/v5/rubik/stat/"
  url += "contracts/long-short-account-ratio"
  par = {"ccy": ccy, "period": "5m"}
  r = requests.get(url, params=par, timeout=8).json()
  if r.get("data"):
   ratio = float(r["data"][0][1])
   pos["longPct"] = ratio / (1 + ratio) * 100
 except Exception:
  pass
 try:
  url = "https://www.okx.com/api/v5/rubik/stat/taker-volume"
  par = {"ccy": ccy, "instType": "CONTRACTS", "period": "5m"}
  r = requests.get(url, params=par, timeout=8).json()
  if r.get("data"):
   buy = float(r["data"][0][1])
   sell = float(r["data"][0][2])
   if sell > 0:
    pos["taker"] = buy / sell
 except Exception:
  pass
 if bybit and "SWAP" in inst:
  try:
   url = "https://api.bybit.com/v5/market/tickers"
   par = {"category": "linear", "symbol": bybit}
   r = requests.get(url, params=par, timeout=8).json()
   lst = r