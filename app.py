import streamlit as st
import requests
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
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
TF = {"M1": "1m", "M5": "5m"}
TF["M15"] = "15m"
TF["H1"] = "1H"

c1, c2, c3 = st.columns([3, 1, 1])
symbol = c1.selectbox("Symbol", list(SYMBOLS))
tf = c2.selectbox("TF", ["M5", "M15", "H1"], index=1)
if c3.button("Refresh"):
 st.cache_data.clear()
 st.rerun()

code = SYMBOLS[symbol]
tz = ZoneInfo("Africa/Johannesburg")
nowSA = datetime.now(tz)

@st.cache_data(ttl=20, show_spinner=False)
def getData(inst, t):
 rows = []
 for ep in ["history-candles", "candles"]:
  url = "https://www.okx.com/api/v5/market/"
  url += ep
  par = {"instId": inst, "bar": TF[t]}
  par["limit"] = "300"
  r = requests.get(url, params=par, timeout=10)
  r = r.json()
  if r.get("data"):
   rows += r["data"]
 if not rows:
  raise ValueError("No OKX data")
 cols = ["time", "Open", "High", "Low"]
 cols += ["Close", "Volume", "a", "b", "c"]
 df = pd.DataFrame(rows, columns=cols)
 df = df.drop_duplicates("time", keep="last")
 times = df["time"].astype(float)
 df["time"] = pd.to_datetime(times, unit="ms", utc=True)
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
prev = None
if len(days) > 1:
 prev = days[-2]

ema = h1["Close"].ewm(span=50).mean()
ema50 = float(ema.iloc[-1])
tod = d15[d15.index.date == today]
if len(tod) < 10 and prev:
 tod = d15[d15.index.date == prev]
typical = tod["High"] + tod["Low"] + tod["Close"]
typical = typical / 3
vwap = float((typical * tod["Volume"]).sum())
vwap = vwap / float(tod["Volume"].sum())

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
  a = int((r["Low"] - lo) / step)
  a = max(0, a)
  b = int((r["High"] - lo) / step)
  b = min(bins - 1, b)
  if b >= a:
   hist[a:b+1] += r["Volume"] / (b - a + 1)
 centers = lo + step * (np.arange(bins) + .5)
 poc = int(np.argmax(hist))
 a = poc
 b = poc
 vol = hist[poc]
 while vol < hist.sum() * .7:
  if a <= 0 and b >= bins - 1:
   break
  up = -1
  dn = -1
  if b < bins - 1:
   up = hist[b+1]
  if a > 0:
   dn = hist[a-1]
  if up >= dn:
   b += 1
   vol += hist[b]
  else:
   a -= 1
   vol += hist[a]
 out = []
 out.append([label + " POC", float(centers[poc])])
 out.append([label + " VAH", float(centers[b])])
 out.append([label + " VAL", float(centers[a])])
 return out

startDay = today
if prev:
 startDay = prev
frame = d15[d15.index.date >= startDay]
levels = levelsOf(frame, "M15")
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

valid = []
for x in levels:
 if abs(price - x[1]) / price < .03:
  valid.append(x)

pocPrice = price
for x in levels:
 if x[0] == "M15 POC":
  pocPrice = x[1]

scoreBias = 0
if price > ema50:
 scoreBias += 1
else:
 scoreBias -= 1
if price > vwap:
 scoreBias += 1
else:
 scoreBias -= 1
if price > pocPrice:
 scoreBias += 1
else:
 scoreBias -= 1
bias = "NEUTRAL"
if scoreBias >= 2:
 bias = "BULLISH"
if scoreBias <= -2:
 bias = "BEARISH"

def near(p):
 for x in valid:
  if abs(p - x[1]) / price < .002:
   return True
 return False

title = symbol + " " + format(price, ",.2f")
title += " " + bias
st.title(title)
line = "EMA50 " + format(ema50, ",.2f")
line += " | VWAP " + format(vwap, ",.2f")
line += " | POC " + format(pocPrice, ",.2f")
st.caption(line)
st.caption(nowSA.strftime("%Y-%m-%d %H:%M:%S") + " SAST")

view = df.tail(120).copy()
view["EMA50"] = view["Close"].ewm(span=50).mean()
fig = make_subplots(rows=2, cols=1,
                    shared_xaxes=True,
                    row_heights=[.82, .18],
                    vertical_spacing=.02)
candle = go.Candlestick(
 x=view.index,
 open=view["Open"],
 high=view["High"],
 low=view["Low"],
 close=view["Close"],
 name=symbol,
 increasing_line_color="#089981",
 increasing_fillcolor="#089981",
 decreasing_line_color="#f23645",
 decreasing_fillcolor="#f23645")
fig.add_trace(candle, row=1, col=1)
emaLine = go.Scatter(
 x=view.index,
 y=view["EMA50"],
 name="EMA50",
 line=dict(color="#2962ff", width=1))
fig.add_trace(emaLine, row=1, col=1)
colors = []
for _, r in view.iterrows():
 if r["Close"] >= r["Open"]:
  colors.append("rgba(8,153,129,.55)")
 else:
  colors.append("rgba(242,54,69,.55)")
vol = go.Bar(x=view.index,
             y=view["Volume"],
             name="Volume",
             marker_color=colors)
fig.add_trace(vol, row=2, col=1)
for name, lev in valid:
 color = "#787b86"
 if "POC" in name:
  color = "#ff9800"
 if "NAKED" in name:
  color = "#9c27b0"
 if name == "VWAP":
  color = "#2962ff"
 fig.add_hline(y=lev, row=1, col=1,
               line_color=color,
               line_dash="dash",
               line_width=1,
               annotation_text=name,
               annotation_position="top left")
fig.update_layout(
 height=650,
 template="plotly_dark",
 paper_bgcolor="#131722",
 plot_bgcolor="#131722",
 font=dict(color="#d1d4dc", size=11),
 margin=dict(l=10, r=70, t=35, b=10),
 legend=dict(orientation="h", y=1.04, x=0),
 hovermode="x unified",
 dragmode="pan",
 xaxis_rangeslider_visible=False)
fig.update_xaxes(
 gridcolor="#1e222d",
 showspikes=True,
 spikemode="across",
 spikesnap="cursor",
 spikecolor="#787b86",
 spikethickness=1,
 rangebreaks=[dict(bounds=["sat", "mon"])])
fig.update_yaxes(
 side="right",
 gridcolor="#1e222d",
 showspikes=True,
 spikemode="across",
 spikesnap="cursor",
 spikecolor="#787b86",
 spikethickness=1)
fig.update_yaxes(title_text="", row=2, col=1)
config = {"scrollZoom": True,
          "displaylogo": False}
st.plotly_chart(fig, use_container_width=True,
                config=config)

st.subheader("Levels")
rows = []
ordered = sorted(valid, key=lambda z: z[1], reverse=True)
for x in ordered:
 dist = (x[1] - price) / price * 100
 rows.append([x[0], round(x[1], 2), round(dist, 2)])
cols = ["Level", "Price", "Dist %"]
st.dataframe(pd.DataFrame(rows, columns=cols),
             use_container_width=True)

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
  if pd.isna(avg.iloc[i]):
   continue
  if pd.isna(avgVol.iloc[i]):
   continue
  ratio = 0
  if p["Volume"]:
   ratio = c["Volume"] / p["Volume"]
  bull = p["Close"] < p["Open"]
  bull = bull and c["Close"] > c["Open"]
  bull = bull and c["Body"] > avg.iloc[i] * 1.5
  bull = bull and c["Close"] > p["High"]
  bear = p["Close"] > p["Open"]
  bear = bear and c["Close"] < c["Open"]
  bear = bear and c["Body"] > avg.iloc[i] * 1.5
  bear = bear and c["Close"] < p["Low"]
  if not bull and not bear:
   continue
  if ratio <= 1:
   continue
  if c["Volume"] <= avgVol.iloc[i]:
   continue
  prior = view.iloc[i-23:i-3]
  recent = view.iloc[i-4:i]
  sweep = False
  if bull:
   level = float(prior["Low"].min())
   if prevLow:
    level = min(level, prevLow)
   lowRecent = float(recent["Low"].min())
   if lowRecent < level and c["Close"] > level:
    sweep = True
  if bear:
   level = float(prior["High"].max())
   if prevHigh:
    level = max(level, prevHigh)
   highRecent = float(recent["High"].max())
   if highRecent > level and c["Close"] < level:
    sweep = True
  swing = view.iloc[i-11:i-1]
  mss = False
  if bull and c["Close"] > float(swing["High"].max()):
   mss = True
  if bear and c["Close"] < float(swing["Low"].min()):
   mss = True
  entry = (float(p["High"]) + float(p["Low"])) / 2
  after = view.iloc[i+2:]
  touches = 0
  if len(after):
   hit = after["Low"] <= p["High"]
   hit = hit & (after["High"] >= p["Low"])
   touches = int(hit.sum())
  direction = "BEARISH"
  if bull:
   direction = "BULLISH"
  score = 0
  if sweep:
   score += 25
  if mss:
   score += 20
  if ratio >= 2:
   score += 15
  elif ratio >= 1.3:
   score += 10
  else:
   score += 4
  if touches == 0:
   score += 10
  elif touches == 1:
   score += 5
  else:
   score -= 10
  if near(entry):
   score += 10
  if bias == direction:
   score += 10
  elif bias != "NEUTRAL":
   score -= 10
  if bull:
   sl = float(p["Low"])
   tg = []
   for x in valid:
    if x[1] > entry + abs(entry - sl):
     tg.append(x)
   tp = entry + 2 * abs(entry - sl)
   tpName = "2R"
   if tg:
    target = min(tg, key=lambda z: z[1])
    tp = target[1]
    tpName = target[0]
   status = "WAIT"
   if price < sl:
    status = "MISSED"
   elif price <= entry:
    status = "TAPPED"
  else:
   sl = float(p["High"])
   tg = []
   for x in valid:
    if x[1] < entry - abs(sl - entry):
     tg.append(x)
   tp = entry - 2 * abs(sl - entry)
   tpName = "2R"
   if tg:
    target = max(tg, key=lambda z: z[1])
    tp = target[1]
    tpName = target[0]
   status = "WAIT"
   if price > sl:
    status = "MISSED"
   elif price >= entry:
    status = "TAPPED"
  rr = abs(tp - entry) / (abs(entry - sl) or 1)
  sweepTxt = "NO SWEEP"
  if sweep:
   sweepTxt = "SWEEP"
  mssTxt = "NO MSS"
  if mss:
   mssTxt = "MSS"
  row = [label, direction, status]
  row.append(view.index[i-1].strftime("%H:%M"))
  row.append(score)
  row.append(sweepTxt)
  row.append(mssTxt)
  row.append(round(float(ratio), 2))
  row.append(touches)
  row.append(round(entry, 2))
  row.append(round(sl, 2))
  row.append(round(tp, 2))
  row.append(tpName)
  row.append(round(rr, 1))
  out.append(row)
 return out

rows = []
for t in ["M5", "M15", "H1"]:
 rows += scanOB(data[t], t)
rows = sorted(rows, key=lambda x: x[4], reverse=True)

st.subheader("OB Scan")
if rows:
 cols = ["TF", "Dir", "Status", "Time", "Score"]
 cols += ["Sweep", "MSS", "Ratio", "Touch"]
 cols += ["Entry", "SL", "TP", "TP Type", "RR"]
 frame = pd.DataFrame(rows[:10], columns=cols)
 st.dataframe(frame, use_container_width=True)
 top = rows[0]
 if top[4] >= 70 and top[5] == "SWEEP":
  if top[6] == "MSS":
   st.success("TRADE SETUP " + str(top))
else:
 st.write("No OB today")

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

st.subheader("Engulfing Retest")
erows = []
zones = []
start = max(1, len(h1) - 72)
for i in range(start, len(h1)):
 p = h1.iloc[i-1]
 c = h1.iloc[i]
 for direction in ["BEARISH", "BULLISH"]:
  if isEngulf(p, c, direction):
   zone = [direction, h1.index[i]]
   zone.append(float(c["High"]))
   zone.append(float(c["Low"]))
   zones.append(zone)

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
   if direction == "BEARISH":
    if close < float(swing["Low"].min()):
     mss = True
   if direction == "BULLISH":
    if close > float(swing["High"].max()):
     mss = True
  if not mss:
   continue
  score = 70
  if bias == direction:
   score += 15
  elif bias != "NEUTRAL":
   score -= 15
  if near(entry):
   score += 10
  if direction == "BEARISH":
   sl = float(c["High"])
   tp = entry - 3 * (sl - entry)
   side = "SELL"
   status = "WAIT"
   if price > sl:
    status = "MISSED"
   elif price >= entry:
    status = "TAPPED"
  else:
   sl = float(c["Low"])
   tp = entry + 3 * (entry - sl)
   side = "BUY"
   status = "WAIT"
   if price < sl:
    status = "MISSED"
   elif price <= entry:
    status = "TAPPED"
  row = [side, status, score]
  row.append(view.index[i].strftime("%H:%M"))
  row.append(round(entry, 2))
  row.append(round(sl, 2))
  row.append(round(tp, 2))
  row.append("1:3")
  erows.append(row)

erows = sorted(erows, key=lambda x: x[2], reverse=True)
if erows:
 cols = ["Signal", "Status", "Score", "M5 Time"]
 cols += ["Entry", "SL", "TP", "RR"]
 frame = pd.DataFrame(erows[:5], columns=cols)
 st.dataframe(frame, use_container_width=True)
else:
 st.write("No engulfing setup today")