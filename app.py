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

c1, c2 = st.columns([3, 1])
symbol = c1.selectbox("Symbol", list(SYMBOLS))
tf = c2.selectbox("TF", ["M5", "M15", "H1"], index=1)
code = SYMBOLS[symbol]

@st.cache_data(ttl=1, show_spinner=False)
def getData(inst, t):
 rows = []
 for ep in ["history-candles", "candles"]:
  url = "https://www.okx.com/api/v5/market/"
  url += ep
  par = {"instId": inst, "bar": TF[t]}
  par["limit"] = "300"
  r = requests.get(url, params=par, timeout=5)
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

@st.fragment(run_every=1)
def live():
 tz = ZoneInfo("Africa/Johannesburg")
 nowSA = datetime.now(tz)
 try:
  data = {}
  for t in TF:
   data[t] = getData(code, t)
 except Exception as e:
  st.error("Data error: " + str(e))
  return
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
 title = symbol + " " + tf + " "
 title += format(price, ",.2f") + " " + bias
 st.subheader(title)
 line = "EMA50 " + format(ema50, ",.2f")
 line += " | VWAP " + format(vwap, ",.2f")
 line += " | POC " + format(pocPrice, ",.2f")
 line += " | " + nowSA.strftime("%H:%M:%S")
 st.caption(line)
 view = df.tail(100).copy()
 view["EMA50"] = view["Close"].ewm(span=50).mean()
 fig = make_subplots(rows=2, cols=1,
                     shared_xaxes=True,
                     row_heights=[.85, .15],
                     vertical_spacing=.01)
 candle = go.Candlestick(
  x=view.index,
  open=view["Open"],
  high=view["High"],
  low=view["Low"],
  close=view["Close"],
  name="",
  whiskerwidth=.25,
  increasing_line_color="#089981",
  increasing_fillcolor="#089981",
  increasing_line_width=1,
  decreasing_line_color="#f23645",
  decreasing_fillcolor="#f23645",
  decreasing_line_width=1)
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
   colors.append("rgba(8,153,129,.45)")
  else:
   colors.append("rgba(242,54,69,.45)")
 vol = go.Bar(x=view.index,
              y=view["Volume"],
              name="",
              marker_color=colors,
              marker_line_width=0)
 fig.add_trace(vol, row=2, col=1)
 for name, lev in valid:
  if name in ["M15 VAH", "M15 VAL"]:
   continue
  if name == "H1 EMA50":
   continue
  color = "#787b86"
  if "POC" in name:
   color = "#ff9800"
  if "NAKED" in name:
   color = "#9c27b0"
  if name == "VWAP":
   color = "#2962ff"
  fig.add_hline(y=lev, row=1, col=1,
                line_color=color,
                line_dash="dot",
                line_width=1,
                annotation_text=name,
                annotation_font_size=10,
                annotation_position="top left")
 fig.update_layout(
  height=620,
  template="plotly_dark",
  paper_bgcolor="#131722",
  plot_bgcolor="#131722",
  font=dict(color="#d1d4dc", size=11),
  margin=dict(l=5, r=65, t=10, b=5),
  showlegend=False,
  hovermode="x unified",
  dragmode="pan",
  xaxis_rangeslider_visible=False)
 fig.update_xaxes(
  gridcolor="#1e222d",
  zeroline=False,
  showspikes=True,
  spikemode="across",
  spikesnap="cursor",
  spikecolor="#787b86",
  spikethickness=1,
  tickformat="%H:%M",
  rangebreaks=[dict(bounds=["sat", "mon"])])
 fig.update_yaxes(
  side="right",
  gridcolor="#1e222d",
  zeroline=False,
  showspikes=True,
  spikemode="across",
  spikesnap="cursor",
  spikecolor="#787b86",
  spikethickness=1)
 config = {"scrollZoom": True,
           "displaylogo": False,
           "displayModeBar": False}
 st.plotly_chart(fig, use_container_width=True,
                 config=config)
 st.subheader("Levels")
 rows = []
 ordered = sorted(valid