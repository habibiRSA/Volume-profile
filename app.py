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
TFOKX = {"M1": "1m", "M5": "5m",
         "M15": "15m", "H1": "1H"}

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
  par = {"instId": code, "bar": TFOKX[t],
         "limit": "300"}
  r = requests.get(url, params=par, timeout=10)
  r = r.json()
  if r.get("data"):
   rows += r["data"]
 if not rows:
  raise ValueError("OKX no data for " + code)
 cols = ["time", "Open", "High", "Low", "Close",
         "Volume", "a", "b", "c"]
 df = pd.DataFrame(rows, columns=cols)
 df = df.drop_duplicates("time", keep="last")
 vol = df["Volume"].astype(float)
 rng = df["High"].astype(float)
 rng = rng - df["Low"].astype(float)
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
 while vol < hist.sum() * .7:
  if a <= 0 and b >= bins - 1:
   break
  up = hist[b+1] if b < bins - 1 else -1
  dn = hist[a-1] if a > 0 else -1
  if up >= dn:
   b += 1
   vol += hist[b]
  else:
   a -= 1
   vol += hist[a]
 return [
  {"type": label + " POC",
   "price": float(centers[poc])},
  {"type": label + " VAH",
   "price": float(centers[b])},
  {"type": label + " VAL",
   "price": float(centers[a])},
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

@st.cache_data(ttl=300, show_spinner=False)
def stooq(sym):
 try:
  url = "https://stooq.com/q/l/"
  par = {"s": sym, "f": "sd2t2ohlcv",
         "h": "", "e": "csv"}
  r = requests.get(url, params=par, timeout=8)
  row = pd.read_csv(io.StringIO(r.text)).iloc[0]
  return float(row["Open"]), float(row["Close"])
 except Exception:
  return None, None

@st.cache_data(ttl=300, show_spinner=False)
def goldData():
 g = {"dxy": None, "dxyChg": 0, "xau": None,
      "yield10": None, "silverChg": 0}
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
  url = "https://fred.stlouisfed.org/graph/"
  url += "fredgraph.csv"
  txt = requests.get(url, params={"id": "DGS10"},
                     timeout=8).text
  vals = pd.read_csv(io.StringIO(txt)).iloc[:, 1]
  vals = pd.to_numeric(vals, errors="coerce")
  vals = vals.dropna()
  if len(vals):
   g["yield10"] = float(vals.iloc[-1])
 except Exception:
  pass
 return g

@st.cache_data(ttl=600, show_spinner=False)
def getGEX(ticker):
 try:
  url = "https://cdn.cboe.com/api/global/"
  url += "delayed_quotes/options/"
  url += ticker + ".json"
  head = {"User-Agent": "Mozilla/5.0"}
  d = requests.get(url, timeout=15, headers=head)
  d = d.json()["data"]
  spot = float(d["current_price"])
  tz = ZoneInfo("America/New_York")
  today = datetime.now(tz).date()
  parsed = []
  for o in d["options"]:
   pat = r"(\d{6})([CP])(\d{8})$"
   m = re.search(pat, o["option"])
   if m:
    exp = datetime.strptime(
     m.group(1), "%y%m%d").date()
    strike = int(m.group(3)) / 1000
    parsed.append((exp, m.group(2), strike, o))
  oi = {}
  for exp, typ, strike, o in parsed:
   end = today + timedelta(days=21)
   if today <= exp <= end:
    val = float(o.get("open_interest") or 0)
    oi[exp] = oi.get(exp, 0) + val
  if not oi:
   return None
  want = max(oi, key=lambda k: oi[k])
  callBy = {}
  putBy = {}
  for exp, typ, strike, o in parsed:
   if exp != want:
    continue
   if abs(strike - spot) / spot > .04:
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
  ratio = max(callTot, putTot)
  ratio = ratio / max(min(callTot, putTot), 1)
  return {
   "spot": spot, "callTot": callTot,
   "putTot": putTot,
   "balance": callTot - putTot,
   "dominant": dominant, "ratio": ratio,
   "callBy": callBy, "putBy": putBy,
   "expiry": str(want),
  }
 except Exception:
  return None

@st.cache_data(ttl=60, show_spinner=False)
def getPos(code, bybitCode):
 pos = {"funding": 0, "longPct": 50, "taker": 1,
        "oiUsd": 0, "oiChg": 0,
        "fundOkx": 0, "fundBybit": 0, "crowd": 0}
 ccy = code.split("-")[0]
 try:
  url = "https://www.okx.com/api/v5/public/"
  url += "funding-rate"
  r = requests.get(url, params={"instId": code},
                   timeout=8).json()
  if r.get("data"):
   val = float(r["data"][0]["fundingRate"]) * 100
   pos["fundOkx"] = val
   pos["funding"] = val
 except Exception:
  pass
 try:
  url = "https://www.okx.com/api/v5/public/"
  url += "open-interest"
  par = {"instType": "SWAP", "instId": code}
  r = requests.get(url, params=par, timeout=8)
  r = r.json()
  if r.get("data"):
   pos["oiUsd"] = float(
    r["data"][0].get("oiUsd") or 0)
 except Exception:
  pass
 try:
  url = "https://www.okx.com/api/v5/rubik/stat/"
  url += "contracts/open-interest-history"
  par = {"ccy": ccy, "period": "5m"}
  r = requests.get(url, params=par, timeout=8)
  r = r.json()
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
  r = requests.get(url, params=par, timeout=8)
  r = r.json()
  if r.get("data"):
   ratio = float(r["data"][0][1])
   pos["longPct"] = ratio / (1 + ratio) * 100
 except Exception:
  pass
 try:
  url = "https://www.okx.com/api/v5/rubik/stat/"
  url += "taker-volume"
  par = {"ccy": ccy, "instType": "CONTRACTS",
         "period": "5m"}
  r = requests.get(url, params=par, timeout=8)
  r = r.json()
  if r.get("data"):
   buy = float(r["data"][0][1])
   sell = float(r["data"][0][2])
   if sell > 0:
    pos["taker"] = buy / sell
 except Exception:
  pass
 if bybitCode and "SWAP" in code:
  try:
   url = "https://api.bybit.com/v5/market/tickers"
   par = {"category": "linear",
          "symbol": bybitCode}
   r = requests.get(url, params=par, timeout=8)
   r = r.json()
   lst = r.get("result", {}).get("list")
   if lst:
    val = float(lst[0]["fundingRate"]) * 100
    pos["fundBybit"] = val
    funds = [pos["fundOkx"], pos["fundBybit"]]
    funds = [x for x in funds if x != 0]
    if funds:
     pos["funding"] = statistics.median(funds)
  except Exception:
   pass
 crowd = max(-25, min(25, pos["funding"] * 700))
 crowd += max(-25, min(25,
               (pos["longPct"] - 50) * 1.7))
 crowd += max(-10, min(10,
               (pos["taker"] - 1) * 35))
 pos["crowd"] = int(max(-85, min(85, round(crowd))))
 return pos

try:
 data = {}
 for t in TFOKX:
  data[t] = getData(code, t).copy()
except Exception as e:
 st.error("Data error: " + str(e))
 st.stop()

df = data[tf]
d15 = data["M15"]
h1 = data["H1"]
price = float(df["Close"].iloc[-1])
today = df.index[-1].date()
days = sorted(set(d15.index.date))
prev = days[-2] if len(days) >= 2 else None
closed = (nowSA.date() - today).days >= 1
marketClosed = closed and symbol in ["US100", "US30"]

levels = levelsOf(
 d15[d15.index.date >= (prev or today)], "M15")
prevHigh = None
prevLow = None
if prev:
 yday = d15[d15.index.date == prev]
 tod = d15[d15.index.date == today]
 prevHigh = float(yday["High"].max())
 prevLow = float(yday["Low"].min())
 levels.append({"type": "PrevDay High",
                "price": prevHigh})
 levels.append({"type": "PrevDay Low",
                "price": prevLow})
 for lev in levelsOf(yday, "PrevDay"):
  hit = ((tod["Low"] <= lev["price"]) &
         (tod["High"] >= lev["price"])).any()
  if not bool(hit):
   lev["type"] += " NAKED"
   levels.append(lev)

valid = []
for lev in levels:
 if abs(price - lev["price"]) / price < .03:
  valid.append(lev)

def near(p):
 for lev in valid:
  if abs(p - lev["price"]) / price < .002:
   return True
 return False

ema = h1["Close"].ewm(span=50, adjust=False).mean()
ema50 = float(ema.iloc[-1])
todFrame = d15[d15.index.date == today]
if len(todFrame) < 10 and prev:
 todFrame = d15[d15.index.date == prev]
typical = (todFrame["High"] + todFrame["Low"] +
           todFrame["Close"]) / 3
volSum = todFrame["Volume"].sum()
if volSum:
 vwap = float((typical * todFrame["Volume"]).sum()
              / volSum)
else:
 vwap = price
poc = [x for x in levels if x["type"] == "M15 POC"]
biasScore = 0
biasScore += 1 if price > ema50 else -1
biasScore += 1 if price > vwap else -1
if poc:
 biasScore += 1 if price > poc[0]["price"] else -1
if biasScore >= 2:
 bias = "BULLISH"
elif biasScore <= -2:
 bias = "BEARISH"
else:
 bias = "NEUTRAL"

pos = getPos(code, bybitCode)
gold = goldData() if isGold else None
if gold:
 gold = dict(gold)
 if gold["xau"]:
  gold["premium"] = price - gold["xau"]
 else:
  gold["premium"] = 0

if symbol == "US100":
 gexTicker = "QQQ"
elif symbol == "US30":
 gexTicker = "SPX"
elif isGold:
 gexTicker = "GLD"
else:
 gexTicker = None
gex = getGEX(gexTicker) if gexTicker else None
gexBias = "NONE"
if gex:
 big = max(gex["callTot"], gex["putTot"])
 if gex["ratio"] >= 1.8 and big > 20e6:
  if gex["dominant"] == "PUT":
   gexBias = "BEARISH"
  else:
   gexBias = "BULLISH"

if marketClosed:
 session = "MARKET CLOSED"
elif 9 <= nowSA.hour < 12:
 session = "London"
elif 15 <= nowSA.hour < 18:
 session = "NY/COMEX"
else:
 session = "Asian chop"

price1h = float(d15["Close"].iloc[-5])
if pos["oiChg"] > 0 and price > price1h:
 oiLabel = "OI up + price up = new longs"
elif pos["oiChg"] > 0 and price < price1h:
 oiLabel = "OI up + price down = new shorts"
elif pos["oiChg"] < 0 and price > price1h:
 oiLabel = "OI down + price up = short covering"
elif pos["oiChg"] < 0:
 oiLabel = "OI down + price down = long closing"
else:
 oiLabel = "OI flat"

st.markdown("## " + symbol + " " + fmt(price)
            + " " + bias)
pocTxt = fmt(poc[0]["price"]) if poc else "-"
line = "HTF EMA50 " + fmt(ema50)
line += " | VWAP " + fmt(vwap)
line += " | POC " + pocTxt
line += " | " + session
line += " | " + nowSA.strftime("%H:%M:%S")
line += " SAST"
st.caption(line)

line = "Funding " + format(pos["funding"], "+.4f")
line += "% Long " + format(pos["longPct"], ".0f")
line += "% Taker " + format(pos["taker"], ".2f")
line += " Crowd " + format(pos["crowd"], "+d")
line += " | OI $" + format(pos["oiUsd"] / 1e6, ".0f")
line += "M (" + format(pos["oiChg"], "+.2f")
line += "% 1h) " + oiLabel
st.caption(line)

if gold:
 line = "GOLD DXY " + str(gold["dxy"])
 line += " (" + format(gold["dxyChg"], "+.2f") + "%)"
 line += " US10Y " + str(gold["yield10"]) + "%"
 line += " XAU " + str(gold["xau"])
 line += " Basis " + format(gold["premium"], "+.2f")
 line += " Silver "
 line += format(gold["silverChg"], "+.2f") + "%"
 st.caption(line)
 line = "Funding OKX "
 line += format(pos["fundOkx"], "+.4f") + "%"
 line += " Bybit "
 line += format(pos["fundBybit"], "+.4f") + "%"
 st.caption(line)

if gexTicker:
 if gex:
  line = gexTicker + " GEX bias only exp "
  line += gex["expiry"]
  line += " Bal " + money(gex["balance"])
  line += " " + gex["dominant"]
  line += " " + format(gex["ratio"], ".1f") + ":1"
  line += " Bias " + gexBias
  st.caption(line)
 else:
  st.caption(gexTicker + " GEX no data")

def scan(frame, label, want):
 out = []
 view = frame.copy()
 if len(view) > 2:
  if view.index[-1].date() == nowSA.date():
   view = view.iloc[:-1]
 view["Body"] = (view["Close"] - view["Open"]).abs()
 avg = view["Body"].rolling(20).mean()
 avg = avg.fillna(view["Body"].mean())
 avgVol = view["Volume"].rolling(20).mean()
 avgVol = avgVol.fillna(view["Volume"].mean())
 for i in range(22, len(view)):
  if view.index[i].date() != want:
   continue
  p = view.iloc[i-1]
  c = view.iloc[i]
  if p["Volume"]:
   ratio = float(c["Volume"] / p["Volume"])
  else:
   ratio = 0
  bull = p["Close"] < p["Open"]
  bull = bull and c["Close"] > c["Open"]
  bull = bull and c["Body"] > avg.iloc[i] * 1.5
  bull = bull and c["Close"] > p["High"]
  bear = p["Close"] > p["Open"]
  bear = bear and c["Close"] < c["Open"]
  bear = bear and c["Body"] > avg.iloc[i] * 1.5
  bear = bear and c["Close"] < p["Low"]
  if not (bull or bear):
   continue
  if ratio <= 1 or c["Volume"] <= avgVol.iloc[i]:
   continue
  prior = view.iloc[i-23:i-3]
  recent = view.iloc[max(0, i-4):i]
  sweep = False
  sweepType = ""
  if bull:
   level = float(prior["Low"].min())
   if prevLow:
    level = min(level, prevLow)
   if float(recent["Low"].min()) < level:
    if c["Close"] > level:
     sweep = True
     sweepType = "SSL sweep"
  else:
   level = float(prior["High"].max())
   if prevHigh:
    level = max(level, prevHigh)
   if float(recent["High"].max()) > level:
    if c["Close"] < level:
     sweep = True
     sweepType = "BSL sweep"
  swing = view.iloc[i-11:i-1]
  if bull:
   mss = bool(c["Close"] >
              float(swing["High"].max()))
  else:
   mss = bool(c["Close"] <