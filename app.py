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
        "src": "OKX", "oiUsd": 0, "oiChg": 0,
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
  r = requests.get(url, params=par, timeout=8).json()
  if r.get("data"):
   pos["oiUsd"] = float(
    r["data"][0].get("oiUsd") or 0)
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
  url = "https://www.okx.com/api/v5/rubik/stat/"
  url += "taker-volume"
  par = {"ccy": ccy, "instType": "CONTRACTS",
         "period": "5m"}
  r = requests.get(url, params=par, timeout=8).json()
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
     pos["src"] = "OKX+Bybit"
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
              float(swing["Low"].min()))
  after = view.iloc[i+2:]
  if len(after):
   hit = (after["Low"] <= p["High"])
   hit = hit & (after["High"] >= p["Low"])
   touches = int(hit.sum())
  else:
   touches = 0
  fvg = False
  if i + 1 < len(view):
   n = view.iloc[i+1]
   if bull:
    fvg = bool(n["Low"] > p["High"] and
               c["Low"] > p["High"])
   else:
    fvg = bool(n["High"] < p["Low"] and
               c["High"] < p["Low"])
  day = "Today" if want == today else "PrevDay"
  direction = "BULLISH" if bull else "BEARISH"
  out.append({
   "tf": label, "day": day, "dir": direction,
   "time": view.index[i-1],
   "high": float(p["High"]),
   "low": float(p["Low"]),
   "ratio": ratio, "touches": touches,
   "fvg": fvg, "sweep": sweep,
   "sweepType": sweepType, "mss": mss,
   "likely": False,
  })
 return out

signals = []
for t in ["M5", "M15", "H1"]:
 signals += scan(data[t], t, today)
if prev:
 for t in ["M15", "H1"]:
  signals += scan(data[t], t, prev)

tfRank = {"M5": 1, "M15": 2, "H1": 3}
signals = sorted(
 signals, key=lambda z: tfRank[z["tf"]],
 reverse=True)
dedup = []
for s in signals:
 mid = (s["high"] + s["low"]) / 2
 dup = False
 for d in dedup:
  dmid = (d["high"] + d["low"]) / 2
  same = d["dir"] == s["dir"]
  same = same and d["day"] == s["day"]
  same = same and abs(dmid - mid) / price < .001
  if same:
   dup = True
 if not dup:
  dedup.append(s)
signals = dedup

for s in signals:
 mid = (s["high"] + s["low"]) / 2
 dist = abs(price - mid) / price * 100
 age = nowSA - s["time"].to_pydatetime()
 ageH = age.total_seconds() / 3600
 s["ageH"] = ageH
 score = 0
 score += 25 if s["sweep"] else 0
 score += 20 if s["mss"] else 0
 if s["ratio"] >= 2:
  score += 15
 elif s["ratio"] >= 1.3:
  score += 10
 else:
  score += 4
 if s["touches"] == 0:
  score += 10
 elif s["touches"] == 1:
  score += 5
 else:
  score -= 10
 score += 10 if near(mid) else 0
 score += 5 if s["fvg"] else 0
 if bias == s["dir"]:
  score += 10
 elif bias != "NEUTRAL":
  score -= 10
 score += 5 if .2 <= dist < .8 else 0
 if s["day"] == "Today" and ageH > 6:
  score -= 10
 sign = 1 if s["dir"] == "BEARISH" else -1
 if sign * pos["crowd"] > 40:
  score += 5
 if sign * pos["crowd"] < -40:
  score -= 5
 if gexBias == s["dir"]:
  score += 5
 if gexBias not in ["NONE", s["dir"]]:
  score -= 5
 if gold and sign * gold["dxyChg"] > .2:
  score += 5
 if gold and sign * gold["dxyChg"] < -.2:
  score -= 5
 s["score"] = int(max(0, min(100, score)))

likely = []
bullGroup = []
bearGroup = []
for s in signals:
 mid = (s["high"] + s["low"]) / 2
 if s["dir"] == "BULLISH" and mid < price:
  bullGroup.append(s)
 if s["dir"] == "BEARISH" and mid > price:
  bearGroup.append(s)
for group in [bullGroup, bearGroup]:
 if group:
  best = max(group, key=lambda z: z["score"])
  best["likely"] = True
  likely.append(best)

if len(likely) == 2:
 a, b = likely
 overlap = not (a["high"] < b["low"] or
                b["high"] < a["low"])
 if overlap:
  keep = max(likely, key=lambda z: z["score"])
  for s in likely:
   if s is not keep:
    s["likely"] = False
  likely = [keep]

trades = []
for s in likely:
 entry = (s["high"] + s["low"]) / 2
 if s["dir"] == "BULLISH":
  sl = s["low"]
  side = "BUY"
  tg = [x for x in valid
        if x["price"] > entry + abs(entry - sl)]
  target = None
  if tg:
   target = min(tg, key=lambda z: z["price"])
  if target:
   tp = target["price"]
   tpName = target["type"]
  else:
   tp = entry + 2 * abs(entry - sl)
   tpName = "2R"
  if tp <= entry:
   tp = entry + 2 * abs(entry - sl)
   tpName = "2R"
  if price < sl:
   s["status"] = "MISSED"
  elif price <= entry:
   s["status"] = "TAPPED"
  elif price <= s["high"]:
   s["status"] = "INSIDE ZONE"
  else:
   s["status"] = "WAIT"
 else:
  sl = s["high"]
  side = "SELL"
  tg = [x for x in valid
        if x["price"] < entry - abs(sl - entry)]
  target = None
  if tg:
   target = max(tg, key=lambda z: z["price"])
  if target:
   tp = target["price"]
   tpName = target["type"]
  else:
   tp = entry - 2 * abs(sl - entry)
   tpName = "2R"
  if tp >= entry:
   tp = entry - 2 * abs(sl - entry)
   tpName = "2R"
  if price > sl:
   s["status"] = "MISSED"
  elif price >= entry:
   s["status"] = "TAPPED"
  elif price >= s["low"]:
   s["status"] = "INSIDE ZONE"
  else:
   s["status"] = "WAIT"
 rr = abs(tp - entry) / (abs(entry - sl) or 1)
 s["entry"] = entry
 s["sl"] = sl
 s["tp"] = tp
 s["rr"] = rr
 s["tpName"] = tpName
 ok = not marketClosed
 ok = ok and s["status"] != "MISSED"
 ok = ok and s["sweep"] and s["mss"]
 ok = ok and s["score"] >= 70 and rr >= 1.2
 if ok:
  trades.append({
   "side": side, "tf": s["tf"],
   "entry": entry, "sl": sl, "tp": tp,
   "rr": rr, "score": s["score"], "signal": s,
  })

for tr in trades:
 sig = tr["signal"]
 msg = "TRADE " + tr["side"] + " " + tr["tf"]
 msg += " " + sig["status"]
 msg += " " + sig["sweepType"] + " MSS"
 msg += " Entry " + fmt(tr["entry"])
 msg += " SL " + fmt(tr["sl"])
 msg += " TP " + fmt(tr["tp"])
 msg += " " + sig["tpName"]
 msg += " RR 1:" + format(tr["rr"], ".1f")
 msg += " Score " + str(tr["score"]) + "/100"
 st.success(msg)

if likely and not trades:
 for s in likely:
  msg = "WATCH " + s["dir"] + " OB " + s["tf"]
  msg += " " + s["status"]
  msg += " Score " + str(s["score"]) + "/100"
  msg += " " + (s["sweepType"] or "NO SWEEP")
  msg += " " + ("MSS" if s["mss"] else "NO MSS")
  msg += " " + format(s["ratio"], ".2f") + "x"
  msg += " Age " + format(s["ageH"], ".1f") + "h"
  st.warning(msg)

def isEngulf(p, c, direction):
 if direction == "BEARISH":
  ok = p["Close"] > p["Open"]
  ok = ok and c["Close"] < c["Open"]
  ok = ok and c["Open"] >= p["Close"]
  ok = ok and c["Close"] <= p["Open"]
  return bool(ok)
 ok = p["Close"] < p["Open"]
 ok = ok and c["Close"] > c["Open"]
 ok = ok and c["Open"] <= p["Close"]
 ok = ok and c["Close"] >= p["Open"]
 return bool(ok)

def scanEngulf():
 out = []
 h1f = data["H1"]
 m5f = data["M5"]
 m1f = data["M1"]
 zones = []
 start = max(1, len(h1f) - 72)
 for i in range(start, len(h1f)):
  p = h1f.iloc[i - 1]
  c = h1f.iloc[i]
  for direction in ["BEARISH", "BULLISH"]:
   if not isEngulf(p, c, direction):
    continue
   zones.append({
    "dir": direction,
    "time": h1f.index[i],
    "high": float(c["High"]),
    "low": float(c["Low"]),
   })
 for z in zones:
  view = m5f[m5f.index > z["time"]]
  view = view[view.index.date == today]
  for i in range(1, len(view)):
   p = view.iloc[i - 1]
   c = view.iloc[i]
   if not isEngulf(p, c, z["dir"]):
    continue
   mid = (float(c["Open"]) +
          float(c["Close"])) / 2
   if mid < z["low"] or mid > z["high"]:
    continue
   t5 = view.index[i]
   m1 = m1f[m1f.index <= t5].tail(45)
   if len(m1) < 15:
    continue
   mss = False
   for j in range(10, len(m1)):
    swing = m1.iloc[j - 10:j]
    close = float(m1.iloc[j]["Close"])
    if z["dir"] == "BEARISH":
     low = float(swing["Low"].min())
     if close < low:
      mss = True
    else:
     high = float(swing["High"].max())
     if close > high:
      mss = True
   if not mss:
    continue
   entry = mid
   if z["dir"] == "BEARISH":
    sl = float(c["High"])
    tp = entry - 3 * (sl - entry)
    if price > sl:
     status = "MISSED"
    elif price >= entry:
     status = "RETEST TAPPED"
    else:
     status = "WAIT RETEST"
   else:
    sl = float(c["Low"])
    tp = entry + 3 * (entry - sl)
    if price < sl:
     status = "MISSED"
    elif price <= entry:
     status = "RETEST TAPPED"
    else:
     status = "WAIT RETEST"
   score = 70
   if bias == z["dir"]:
    score += 15
   elif bias != "NEUTRAL":
    score -= 15
   if near(entry):
    score += 10
   if session in ["London", "NY/COMEX"]:
    score += 5
   out.append({
    "dir": z["dir"], "time": t5,
    "zoneHigh": z["high"],
    "zoneLow": z["low"],
    "high": float(c["High"]),
    "low": float(c["Low"]),
    "entry": entry, "sl": sl, "tp": tp,
    "status": status,
    "score": int(max(0, min(100, score))),
   })
 dedupE = []
 ordered = sorted(out, key=lambda x: x["score"],
                  reverse=True)
 for s in ordered:
  dup = False
  for d in dedupE:
   same = d["dir"] == s["dir"]
   dist = abs(d["entry"] - s["entry"])
   if same and dist / price < .001:
    dup = True
  if not dup:
   dedupE.append(s)
 return dedupE[:4]

engulfSignals = scanEngulf()
for s in engulfSignals:
 if s["status"] == "MISSED":
  continue
 if s["dir"] == "BEARISH":
  side = "SELL"
 else:
  side = "BUY"
 msg = "ENGULF " + side + " " + s["status"]
 msg += " Score " + str(s["score"]) + "/100"
 msg += " Entry " + fmt(s["entry"])
 msg += " SL " + fmt(s["sl"])
 msg += " TP 1:3 " + fmt(s["tp"])
 if s["score"] >= 70:
  st.success(msg)
 else:
  st.warning(msg)

view = df.tail(160)
vpV = profileOf(view) if showVP else []
fixed = df[df.index.date == today]
fixedDate = today
if len(fixed) < 10 and prev:
 fixed = df[df.index.date == prev]
 fixedDate = prev
vpF = profileOf(fixed) if showFixedVP else []

candles = []
volumes = []
for t, r in view.iterrows():
 ts = int(t.timestamp()) + 7200
 candles.append({
  "time": ts, "open": float(r["Open"]),
  "high": float(r["High"]),
  "low": float(r["Low"]),
  "close": float(r["Close"]),
 })
 if r["Close"] >= r["Open"]:
  color = "#089981"
 else:
  color = "#f23645"
 volumes.append({
  "time": ts, "value": float(r["Volume"]),
  "color": color,
 })

raw = []
for lev in valid:
 if "POC" in lev["type"]:
  color = "#f23645"
 else:
  color = "#2962ff"
 raw.append({"price": lev["price"],
             "color": color,
             "title": lev["type"]})
raw.append({"price": vwap, "color": "#ff9800",
            "title": "VWAP"})
raw.append({"price": ema50, "color": "#9c27b0",
            "title": "H1 EMA50"})

draw = []
for s in signals:
 if s["day"] == "Today" and s["tf"] == tf:
  draw.append(s)
if onlyLikely:
 draw = [s for s in draw if s["likely"]]
for s in likely:
 if s not in draw:
  draw.append(s)

for s in draw:
 if s["dir"] == "BULLISH":
  col = "#089981"
 else:
  col = "#f23645"
 title = "STAR " if s["likely"] else ""
 title += s["dir"] + " OB "
 title += str(s["score"]) + "/100 "
 title += s["sweepType"]
 raw.append({"price": s["high"], "color": col,
             "title": title})
 raw.append({"price": s["low"], "color": col,
             "title": "OB bottom"})

for tr in trades:
 sig = tr["signal"]
 raw.append({
  "price": tr["entry"], "color": "#ffffff",
  "title": tr["side"] + " ENTRY "
           + str(tr["score"])})
 raw.append({"price": tr["sl"],
             "color": "#f23645", "title": "SL"})
 tpTitle = "TP " + sig["tpName"]
 tpTitle += " RR1:" + format(tr["rr"], ".1f")
 raw.append({"price": tr["tp"],
             "color": "#089981",
             "title": tpTitle})

for s in engulfSignals:
 if s["dir"] == "BULLISH":
  col = "#089981"
 else:
  col = "#f23645"
 title = "ENGULF " + s["dir"]
 title += " " + str(s["score"]) + "/100"
 raw.append({"price": s["zoneHigh"],
             "color": col,
             "title": "HTF EG zone top"})
 raw.append({"price": s["zoneLow"],
             "color": col,
             "title": "HTF EG zone bottom"})
 raw.append({"price": s["entry"],
             "color": "#ffffff",
             "title": title + " ENTRY"})
 raw.append({"price": s["sl"],
             "color": "#f23645",
             "title": "ENGULF SL"})
 raw.append({"price": s["tp"],
             "color": "#089981",
             "title": "ENGULF TP 1:3"})

lines = []
for item in raw:
 found = None
 for e in lines:
  dist = abs(e["price"] - item["price"])
  if dist / price < .0002:
   found = e
 if found:
  if item["title"] not in found["title"]:
   found["title"] += " | " + item["title"]
 else:
  lines.append(dict(item))

vStart = int(view.index[0].timestamp()) + 7200
vEnd = int(view.index[-1].timestamp()) + 7200
markers = {}
for s in draw:
 ts = int(s["time"].timestamp()) + 7200
 if vStart <= ts <= vEnd:
  if ts in markers:
   markers[ts]["text"] += "+OB"
  else:
   if s["dir"] == "BULLISH":
    col = "#089981"
   else:
    col = "#f23645"
   markers[ts] = {
    "time": ts, "position": "aboveBar",
    "color": col, "shape": "arrowDown",
    "text": "OB",
   }
markerList = [markers[k] for k in sorted(markers)]

if isGold:
 bucket = 1
elif symbol in ["US100", "US30"]:
 bucket = 5
else:
 bucket = 10
liveTf = TFOKX[tf]

html = r"""
<style>
body{margin:0;background:#131722;color:#d1d4dc;
font-family:Arial;font-size:12px}
#top{display:flex;gap:10px;flex-wrap:wrap;
background:#1e222d;padding:6px}
#box{position:relative;height:520px}
#chart{height:520px}
#cv{position:absolute;left:0;top:0;
pointer-events:none;z-index:5}
#book{display:__DISPLAY__}
table{width:100%;text-align:center}
.bid{color:#089981}.ask{color:#f23645}
</style>
<div id="top">
<b>__SYMBOL__ __TF__ OKX LIVE</b>
<span id="ohlc"></span>
<span id="tape"></span>
<span id="liq"></span>
</div>
<div id="box">
<div id="chart"></div>
<canvas id="cv"></canvas>
</div>
<div id="book">
<div id="wall" style="text-align:center"></div>
<table>
<tr><th>BID</th><th>PRICE</th><th>ASK</th></tr>
<tbody id="rows"></tbody>
</table>
</div>
<script src="https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js"></script>
<script>
const el=id=>document.getElementById(id);
const box=el('box');
const chart=LightweightCharts.createChart(
el('chart'),
{layout:{background:{color:'#131722'},
textColor:'#d1d4dc'},
grid:{vertLines:{color:'#1e222d'},
horzLines:{color:'#1e222d'}},
timeScale:{timeVisible:true}});
const s=chart.addCandlestickSeries(
{upColor:'#089981',downColor:'#f23645',
borderVisible:false,wickUpColor:'#089981',
wickDownColor:'#f23645'});
const v=chart.addHistogramSeries(
{priceScaleId:''});
chart.priceScale('').applyOptions(
{scaleMargins:{top:.86,bottom:0}});
s.setData(__CANDLES__);
v.setData(__VOLUMES__);
s.setMarkers(__MARKERS__);
__LINES__.forEach(l=>s.createPriceLine(
{price:l.price,color:l.color,lineWidth:1,
lineStyle:2,title:l.title}));
chart.timeScale().fitContent();
let walls=[],bubbles=[],cand={};
let lastId=0,first=true,delta=0;
let live=null,lastP=0,disp=0;
let sockets=[],timers=[],busy={},dead=false;
const vpV=__VPV__,vpF=__VPF__,BKT=__BUCKET__;
const fmt=n=>n>=100?n.toFixed(0):n.toFixed(1);
window.addEventListener('pagehide',()=>{
 dead=true;
 sockets.forEach(ws=>{
  try{ws.close()}catch(e){}});
 timers.forEach(clearInterval);
});
window.addEventListener('resize',()=>{
 if(chart.resize)
  chart.resize(box.clientWidth,520);
 draw();
});
function every(fn,ms){
 timers.push(setInterval(fn,ms));
}
function med(a){
 let b=[...a].sort((x,y)=>x-y);
 b.pop();
 return b[Math.floor(b.length/2)]||0;
}
function track(side,price,size,m){
 if("__WALL__"!=="1")return;
 if(!price||size<m*4)return;
 let now=Date.now();
 let act=walls.find(w=>w.side===side&&
  w.status==="ACTIVE");
 if(act&&Math.abs(price-act.price)<=BKT*3){
  act.price=price;act.size=size;
  act.peak=Math.max(act.peak,size);
  return;
 }
 let k=side+Math.round(price/BKT);
 if(!cand[k])
  cand[k]={n:0,first:now,last:now};
 cand[k].n++;cand[k].last=now;
 if(cand[k].n<3)return;
 walls=walls.filter(w=>!(w.side===side&&
  w.status==="ACTIVE"));
 walls.push({side,price,size,peak:size,
  absorbed:0,start:cand[k].first,end:null,
  remove:null,status:"ACTIVE",
  confirmed:false});
}
function bubble(w){
 let now=Date.now();
 let old=bubbles.find(b=>b.side===w.side&&
  Math.abs(b.price-w.price)<=BKT*2&&
  now-b.time<60000);
 if(old){
  old.usd=w.absorbed;old.time=now;return;
 }
 bubbles.push({side:w.side,price:w.price,
  usd:w.absorbed,time:now});
 bubbles=bubbles.slice(-8);
}
function check(B,A,mid){
 let now=Date.now();
 walls.forEach(w=>{
  if(w.status!=="ACTIVE")return;
  if(now-w.start<5000)return;
  let book=w.side==="BID"?B:A,ns=0;
  Object.keys(book).forEach(k=>{
   if(Math.abs(+k-w.price)<=BKT*2)
    ns=Math.max(ns,book[k]);
  });
  if(Math.abs(mid-w.price)<=BKT){
   if(w.absorbed>w.peak*.2)bubble(w);
   w.status="TESTED";w.end=now;
   w.remove=now+300000;
  }else if(ns<w.peak*.3){
   w.status="SPOOF";w.end=now;
   w.remove=now+300000;
  }else w.size=ns;
 });
 walls=walls.filter(w=>!w.remove||
  now<w.remove);
}
function draw(){
 let now=Date.now();
 bubbles=bubbles.filter(b=>now-b.time<300000);
 Object.keys(cand).forEach(k=>{
  if(now-cand[k].last>10000)delete cand[k];
 });
 const cv=el('cv');
 cv.width=box.clientWidth;cv.height=520;
 const x=cv.getContext('2d');
 x.clearRect(0,0,cv.width,520);
 function prof(p,off,maxW,alpha){
  if(!p.length)return;
  let mv=Math.max(...p.map(z=>z.buy+z.sell),1);
  p.forEach(z=>{
   let y=s.priceToCoordinate(z.price);
   if(y===null)return;
   let tot=z.buy+z.sell;
   let w=tot/mv*maxW;
   let bw=tot?z.buy/tot*w:0;
   let xx=cv.width-70-off;
   x.save();x.globalAlpha=alpha;
   x.fillStyle=z.poc?"#ffeb3b":"#089981";
   x.fillRect(xx-bw,y-2,bw,4);
   x.fillStyle=z.poc?"#ff9800":"#f23645";
   x.fillRect(xx-w,y-2,w-bw,4);
   if(z.poc){
    x.globalAlpha=1;
    x.fillStyle="#ffeb3b";
    x.font="bold 10px Arial";
    x.textAlign="right";
    x.fillText("VP POC",
     Math.max(45