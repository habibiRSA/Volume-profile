import streamlit as st
import requests
import numpy as np
import pandas as pd
import json
import streamlit.components.v1 as components
U = chr(95)
toDatetime = getattr(pd, "to" + U + "datetime")
SYMBOLS = {
 "US100 (OKX)": ("okx","US100-USDT-SWAP"),
 "US30 (OKX)": ("okx","US30-USDT-SWAP"),
 "GOLD-PAXG (Binance)": ("binance","PAXGUSDT"),
 "BTCUSD (Binance)": ("binance","BTCUSDT"),
 "ETHUSD (Binance)": ("binance","ETHUSDT")}
TF = {"M1":"1m","M5":"5m","M15":"15m","H1":"1h"}
TFOKX = {"M1":"1m","M5":"5m","M15":"15m","H1":"1H"}
c1,c2,c3 = st.columns([4,2,1])
symbol = c1.selectbox("Symbol", list(SYMBOLS))
tf = c2.selectbox("TF", ["M1","M5","M15","H1"], index=1)
with c3:
 st.write("")
 with st.popover("Menu"):
  showBook = st.checkbox("Order Book", True)
  showBidWall = st.checkbox("BID wall on chart", True)
  showAskWall = st.checkbox("ASK wall on chart", True)
  showBubble = st.checkbox("Absorption bubble", True)
  onlyLikely = st.checkbox("Only likely tap OB", False)
  showOb = st.checkbox("Order Blocks", True)
  showEng = st.checkbox("Valid Engulfing", True)
  showm1 = st.checkbox("M1 levels", False)
  showm5 = st.checkbox("M5 levels", False)
  showm15 = st.checkbox("M15 levels", True)
  showh1 = st.checkbox("H1 levels", False)
  showPrev = st.checkbox("PrevDay levels", True)
  showHvn = st.checkbox("HVN", True)
  showLvn = st.checkbox("LVN", True)
  showPoc = st.checkbox("POC", True)
  showVah = st.checkbox("VAH", True)
  showVal = st.checkbox("VAL", True)
source,code = SYMBOLS[symbol]

def getData(t):
 if source == "binance":
  url = "https://data-api.binance.vision/api/v3/klines"
  p = {"symbol":code,"interval":TF[t],"limit":1000}
  d = requests.get(url,params=p,timeout=10).json()
  cols = ["time","Open","High","Low","Close","Volume",
          "ct","qv","tr","BuyVolume","bq","i"]
  df = pd.DataFrame(d,columns=cols)
 else:
  url = "https://www.okx.com/api/v5/market/candles"
  p = {"instId":code,"bar":TFOKX[t],"limit":"300"}
  r = requests.get(url,params=p,timeout=10).json()
  cols = ["time","Open","High","Low","Close","Volume",
          "a","b","c"]
  df = pd.DataFrame(r["data"][::-1],columns=cols)
  df["BuyVolume"] = df["Volume"].astype(float)/2
 df["time"] = toDatetime(df["time"].astype(float),
                         unit="ms",utc=True)
 df = getattr(df,"set"+U+"index")("time")
 df = getattr(df,"tz"+U+"convert")("Africa/Johannesburg")
 for col in ["Open","High","Low","Close","Volume","BuyVolume"]:
  df[col] = df[col].astype(float)
 df["SellVolume"] = df["Volume"] - df["BuyVolume"]
 df = df[~df.index.duplicated(keep="last")]
 return df.sort_index()

def makeLevels(df,label,bins=60):
 hist,edges = np.histogram(df["Close"],bins=bins,
                           weights=df["Volume"])
 buy,x = np.histogram(df["Close"],bins=bins,
                      weights=df["BuyVolume"])
 centers = (edges[:-1]+edges[1:])/2
 poc = int(np.argmax(hist)); lo = hi = poc; vol = hist[poc]
 while vol < hist.sum()*0.70 and (lo>0 or hi<bins-1):
  up = hist[hi+1] if hi<bins-1 else -1
  dn = hist[lo-1] if lo>0 else -1
  if up >= dn: hi += 1; vol += hist[hi]
  else: lo -= 1; vol += hist[lo]
 def info(i,typ):
  sub = df[(df["Close"]>=edges[i])&(df["Close"]<=edges[i+1])]
  if sub.empty: return None
  return {"type":label+" "+typ,"price":float(centers[i]),
   "low":float(edges[i]),"high":float(edges[i+1]),
   "vol":float(hist[i]),
   "buy":float(buy[i]/hist[i]*100 if hist[i] else 50),
   "start":sub.index[0],"peak":sub["Volume"].idxmax()}
 lv = [info(poc,"POC"),info(hi,"VAH"),info(lo,"VAL")]
 for i in range(1,bins-1):
  if hist[i]>hist[i-1] and hist[i]>hist[i+1] and hist[i]>hist.mean():
   lv.append(info(i,"HVN"))
  if hist[i]<hist[i-1] and hist[i]<hist[i+1] and hist[i]<hist.mean()*0.7:
   lv.append(info(i,"LVN"))
 keep = [l for l in lv if l and any(z in l["type"] for z in ["POC","VAH","VAL"])]
 keep += sorted([l for l in lv if l and "HVN" in l["type"]],
                key=lambda z:z["vol"],reverse=True)[:3]
 keep += sorted([l for l in lv if l and "LVN" in l["type"]],
                key=lambda z:z["vol"])[:3]
 return keep

try:
 data = {}
 for t in ["M1","M5","M15","H1"]:
  data[t] = getData(t)
except Exception as e:
 st.error("Data error: "+str(e)); st.stop()
df = data[tf]; d15 = data["M15"]
price = float(df["Close"].iloc[-1])
todayDate = df.index[-1].date()
days = sorted(set(d15.index.date))
prevDate = days[-2] if len(days)>=2 else None
levels = []
checks = {"M1":showm1,"M5":showm5,"M15":showm15,"H1":showh1}
for label,show in checks.items():
 if show:
  try: levels += makeLevels(data[label],label)
  except Exception: pass
if showPrev and prevDate:
 try:
  yday = d15[d15.index.date==prevDate]
  today = d15[d15.index.date==todayDate]
  for l in makeLevels(yday,"PrevDay"):
   touched = bool(((today["Low"]<=l["price"])&
                   (today["High"]>=l["price"])).any())
   if not touched:
    l["type"] += " NAKED"; levels.append(l)
 except Exception: pass
if not levels: levels = makeLevels(d15,"M15")
typeMap = {"HVN":showHvn,"LVN":showLvn,"POC":showPoc,
           "VAH":showVah,"VAL":showVal}
levels = [l for l in levels if any(k in l["type"] and v
                                   for k,v in typeMap.items())]
for l in levels:
 l["dist"] = price - l["price"]
 recent = d15["Close"].tail(3)
 broken = (l["price"]<price and bool((recent<l["low"]).all())) or \
          (l["price"]>price and bool((recent>l["high"]).all()))
 l["valid"] = not broken and abs(l["dist"])/price < 0.03
valid = [l for l in levels if l["valid"]]
above = sorted([l for l in valid if l["price"]>price],
               key=lambda z:z["price"])
below = sorted([l for l in valid if l["price"]<price],
               key=lambda z:z["price"],reverse=True)
nextUp = above[0] if above else None
nextDown = below[0] if below else None
tp = [l for l in valid if "POC" in l["type"]]
bias = "NEUTRAL"
if tp:
 pocLevel = min(tp,key=lambda z:abs(z["dist"]))
 bias = "BULLISH" if price>pocLevel["price"] else "BEARISH"
st.markdown(f"## {symbol} {price:,.2f} | Bias: {bias}")
if nextUp and nextDown:
 st.info(f"LONG {nextDown['price']:,.2f} SL {nextDown['low']:,.2f} "
         f"TP {nextUp['price']:,.2f} | SHORT {nextUp['price']:,.2f} "
         f"SL {nextUp['high']:,.2f} TP {nextDown['price']:,.2f}")

def nearLevel(p):
 return any(abs(p-l["price"])/price<0.002 for l in valid)

def scan(frame,tfLabel,dayLabel,wantDate):
 out = []
 view = frame.copy()
 view["Body"] = (view["Close"]-view["Open"]).abs()
 avg = view["Body"].rolling(20).mean()
 avg = avg.fillna(view["Body"].mean())
 avgVol = view["Volume"].rolling(20).mean()
 avgVol = avgVol.fillna(view["Volume"].mean())
 volQ = float(view["Volume"].quantile(0.75))
 for i in range(1,len(view)):
  t = view.index[i]
  if t.date() != wantDate: continue
  p = view.iloc[i-1]; c = view.iloc[i]
  ratio = float(c["Volume"]/p["Volume"]) if p["Volume"] else 0
  if showOb:
   bullOb = (p["Close"]<p["Open"] and c["Close"]>c["Open"] and
             c["Body"]>avg.iloc[i]*1.5 and c["Close"]>p["High"])
   bearOb = (p["Close"]>p["Open"] and c["Close"]<c["Open"] and
             c["Body"]>avg.iloc[i]*1.5 and c["Close"]<p["Low"])
   if (bullOb or bearOb) and ratio>1.0 and c["Volume"]>avgVol.iloc[i]:
    after = view.iloc[i+1:]
    touches = int(((after["Low"]<=p["High"])&
                   (after["High"]>=p["Low"])).sum())
    score = 0
    if ratio>=1.3: score+=1
    if nearLevel((p["High"]+p["Low"])/2): score+=1
    if c["Body"]>avg.iloc[i]*2: score+=1
    if touches<=1: score+=1
    if score>=2:
     out.append({"day":dayLabel,"tf":tfLabel,"kind":"OB",
      "dir":"BULLISH" if bullOb else "BEARISH",
      "time":view.index[i-1],"high":float(p["High"]),
      "low":float(p["Low"]),"close":float(c["Close"]),
      "score":str(score)+"/4","scoreNum":score,
      "touches":touches,"vol":float(c["Volume"]),
      "obVol":float(p["Volume"]),"engVol":float(c["Volume"]),
      "ratio":ratio,
      "buyPct":float(c["BuyVolume"]/c["Volume"]*100 if c["Volume"] else 50)})
  if showEng:
   bull = (p["Close"]<p["Open"] and c["Close"]>c["Open"] and
           c["Close"]>=p["Open"] and c["Open"]<=p["Close"])
   bear = (p["Close"]>p["Open"] and c["Close"]<c["Open"] and
           c["Close"]<=p["Open"] and c["Open"]>=p["Close"])
   if bull or bear:
    rng = float(c["High"]-c["Low"]) or 1
    if bull:
     strength = (c["Close"]-c["Low"])/rng
     side = c["BuyVolume"]>c["SellVolume"]
    else:
     strength = (c["High"]-c["Close"])/rng
     side = c["SellVolume"]>c["BuyVolume"]
    if source!="binance": side = c["Volume"]>=volQ
    score = 0
    if c["Body"]>avg.iloc[i]: score+=1
    if c["Volume"]>=volQ: score+=1
    if side: score+=1
    if nearLevel(float(c["Close"])): score+=1
    if strength>0.7: score+=1
    if score>=4:
     out.append({"day":dayLabel,"tf":tfLabel,"kind":"ENGULFING",
      "dir":"BULLISH" if bull else "BEARISH",
      "time":t,"high":float(c["High"]),"low":float(c["Low"]),
      "close":float(c["Close"]),"score":str(score)+"/5",
      "scoreNum":score,"touches":0,"vol":float(c["Volume"]),
      "obVol":float(p["Volume"]),"engVol":float(c["Volume"]),
      "ratio":ratio,
      "buyPct":float(c["BuyVolume"]/c["Volume"]*100 if c["Volume"] else 50)})
 return out

# Prediction timeframes only: M5, M15, H1
PRED_TFS = ["M5","M15","H1"]
allSignals = []
for t in PRED_TFS:
 allSignals += scan(data[t],t,"Today",todayDate)
if prevDate:
 for t in ["M15","H1"]:
  allSignals += scan(data[t],t,"PrevDay",prevDate)
tfWeight = {"M5":10,"M15":18,"H1":25}
for s in allSignals:
 mid = (s["high"]+s["low"])/2
 distPct = abs(price-mid)/price*100
 tap = 20
 if s["kind"]=="OB":
  tap += tfWeight[s["tf"]]
  tap += s["scoreNum"]*5
  if s["ratio"]>=2: tap += 15
  elif s["ratio"]>=1.3: tap += 10
  elif s["ratio"]>=1: tap += 4
  if s["touches"]==0: tap += 20
  elif s["touches"]==1: tap += 8
  else: tap -= 10
  if nearLevel(mid): tap += 15
  if s["day"]=="PrevDay": tap += 5
  if distPct<0.2: tap += 5
  elif distPct<0.8: tap += 10
  elif distPct>2: tap -= 15
  if bias=="BULLISH" and s["dir"]=="BULLISH": tap += 5
  if bias=="BEARISH" and s["dir"]=="BEARISH": tap += 5
  if s["dir"]=="BULLISH" and mid>price: tap -= 25
  if s["dir"]=="BEARISH" and mid<price: tap -= 25
 else:
  tap = 30 + s["scoreNum"]*8
 s["tap"] = int(max(5,min(95,tap)))
 s["likely"] = False
 # Reversal probability from ratio + tap + touches
 prob = 35
 if s["ratio"]>=2: prob += 25
 elif s["ratio"]>=1.3: prob += 18
 elif s["ratio"]>=1: prob += 8
 if s["touches"]==0: prob += 15
 elif s["touches"]==1: prob += 5
 else: prob -= 10
 if nearLevel(mid): prob += 10
 s["prob"] = int(max(5,min(92,prob)))
obList = [s for s in allSignals if s["kind"]=="OB"]
bullObs = [s for s in obList if s["dir"]=="BULLISH"
           and (s["high"]+s["low"])/2<price]
bearObs = [s for s in obList if s["dir"]=="BEARISH"
           and (s["high"]+s["low"])/2>price]
likelyObs = []
if bullObs:
 best = max(bullObs,key=lambda z:z["tap"])
 best["likely"] = True; likelyObs.append(best)
if bearObs:
 best = max(bearObs,key=lambda z:z["tap"])
 best["likely"] = True; likelyObs.append(best)
# High probability trades only
trades = []
for s in likelyObs:
 entry = (s["high"]+s["low"])/2
 if s["dir"]=="BULLISH":
  sl = s["low"]; side = "BUY"
  targets = [l for l in valid if l["price"]>entry+abs(entry-sl)]
  target = min(targets,key=lambda z:z["price"]) if targets else None
  tpPrice = target["price"] if target else entry+2*abs(entry-sl)
  tpName = target["type"] if target else "2R"
 else:
  sl = s["high"]; side = "SELL"
  targets = [l for l in valid if l["price"]<entry-abs(sl-entry)]
  target = max(targets,key=lambda z:z["price"]) if targets else None
  tpPrice = target["price"] if target else entry-2*abs(sl-entry)
  tpName = target["type"] if target else "2R"
 risk = abs(entry-sl) or 1
 rr = abs(tpPrice-entry)/risk
 s["entry"] = entry; s["sl"] = sl
 s["tpPrice"] = tpPrice; s["tpName"] = tpName; s["rr"] = rr
 if s["tap"]>=75 and s["prob"]>=70 and s["ratio"]>=1.3 \
    and s["touches"]<=1 and rr>=1.2:
  trades.append({"side":side,"tf":s["tf"],"entry":entry,
   "sl":sl,"tp":tpPrice,"tpName":tpName,"rr":rr,
   "tap":s["tap"],"prob":s["prob"],"ratio":s["ratio"],
   "signal":s})
for s in likelyObs:
 st.success(f"★ LIKELY TAP {s['dir']} OB {s['tf']} {s['day']} "
  f"{s['low']:,.2f}-{s['high']:,.2f} Tap {s['tap']}% "
  f"Reversal {s['prob']}% Vol Ratio {s['ratio']:.2f}x "
  f"Touches {s['touches']}")
for tr in trades:
 st.success(f"🔥 HIGH PROBABILITY {tr['side']} {tr['tf']} "
  f"Entry {tr['entry']:,.2f} SL {tr['sl']:,.2f} "
  f"TP {tr['tp']:,.2f} ({tr['tpName']}) RR 1:{tr['rr']:.1f} "
  f"Prob {tr['prob']}% Ratio {tr['ratio']:.2f}x")
if likelyObs and not trades:
 st.warning("No high probability BUY/SELL yet. Wait for Tap 75%+, "
  "Reversal 70%+, Ratio 1.3x+, RR 1.2+")
allSignals = sorted(allSignals,
 key=lambda z:(z["likely"],z["tap"]),reverse=True)
chartSignals = [s for s in allSignals
                if s["day"]=="Today" and s["tf"]==tf]
if onlyLikely:
 chartSignals = [s for s in chartSignals
                 if s["kind"]!="OB" or s["likely"]]
view = df.tail(200).copy()
candles=[]; volumes=[]
for t,r in view.iterrows():
 ts=int(t.timestamp())+7200
 candles.append({"time":ts,"open":float(r["Open"]),
  "high":float(r["High"]),"low":float(r["Low"]),
  "close":float(r["Close"])})
 col="#089981" if r["Close"]>=r["Open"] else "#f23645"
 volumes.append({"time":ts,"value":float(r["Volume"]),"color":col})
lines=[]
for l in valid:
 col="#2962ff"
 if "POC" in l["type"]: col="#f23645"
 if "HVN" in l["type"]: col="#ff9800"
 if "LVN" in l["type"]: col="#e040fb"
 lines.append({"price":float(l["price"]),"color":col,
  "title":l["type"]+" "+str(int(l["price"]))})
drawObs = [s for s in chartSignals if s["kind"]=="OB"]
for s in likelyObs:
 if s not in drawObs: drawObs.append(s)
for s in drawObs:
 col="#089981" if s["dir"]=="BULLISH" else "#f23645"
 if s["likely"]:
  title=f"★ LIKELY TAP {s['tap']}% {s['ratio']:.2f}x {s['tf']} OB"
 else:
  title=s["dir"]+" OB VALID "+s["score"]+" "+f"{s['ratio']:.2f}x"
 lines.append({"price":s["high"],"color":col,"title":title+" top"})
 lines.append({"price":s["low"],"color":col,"title":title+" bottom"})
# BUY/SELL Entry SL TP lines, high probability only
for tr in trades:
 col="#089981" if tr["side"]=="BUY" else "#f23645"
 lines.append({"price":tr["entry"],"color":"#ffffff",
  "title":f"{tr['side']} ENTRY {tr['tf']} {tr['prob']}%"})
 lines.append({"price":tr["sl"],"color":"#f23645",
  "title":f"{tr['side']} SL"})
 lines.append({"price":tr["tp"],"color":"#089981",
  "title":f"{tr['side']} TP {tr['tpName']} RR1:{tr['rr']:.1f}"})
markers={}
for s in chartSignals:
 ts=int(s["time"].timestamp())+7200
 isBull=s["dir"]=="BULLISH"
 label="★OB" if s["likely"] else ("OB" if s["kind"]=="OB" else "ENG")
 if ts in markers:
  markers[ts]["text"] += "+"+label
 else:
  markers[ts]={"time":ts,"position":"aboveBar",
   "color":"#089981" if isBull else "#f23645",
   "shape":"arrowDown","text":"✓ "+label+" "+s["score"]}
# Trade marker at current candle, where trade will be taken on tap
lastTs=int(view.index[-1].timestamp())+7200
for tr in trades:
 isBuy=tr["side"]=="BUY"
 markers[lastTs]={"time":lastTs,
  "position":"belowBar" if isBuy else "aboveBar",
  "color":"#089981" if isBuy else "#f23645",
  "shape":"arrowUp" if isBuy else "arrowDown",
  "text":f"{tr['side']} {tr['prob']}% {tr['tf']}"}
markerList=[markers[k] for k in sorted(markers)]
bucket=10
if "GOLD" in symbol or "ETH" in symbol: bucket=1
if "US" in symbol: bucket=5
display="flex" if showBook else "none"
width="62%" if showBook else "100%"
bidWallOn="1" if showBidWall else "0"
askWallOn="1" if showAskWall else "0"
bubbleOn="1" if showBubble else "0"
liveTf=TF[tf] if source=="binance" else TFOKX[tf]
html="""
<style>
body{margin:0;background:#131722;color:#d1d4dc;
font-family:Trebuchet MS,Arial}
#top{display:flex;gap:14px;align-items:center;
background:#1e222d;padding:7px 12px;font-size:13px;
border-bottom:1px solid #2a2e39}
#top b{color:#fff;font-size:15px}
#wrap{display:flex}
#chartBox{position:relative;width:WIDTHX;height:650px}
#chart{width:100%;height:650px}
#wallCanvas{position:absolute;left:0;top:0;
pointer-events:none;z-index:5}
#book{display:DISPLAYX;flex-direction:column;width:38%;
height:650px;background:#1e222d;border-left:1px solid #2a2e39}
#wall{text-align:center;font-size:12px;padding:5px;
background:#131722}
table{width:100%;font-size:13px;border-collapse:collapse}
td,th{padding:5px;text-align:center}
.bid{color:#089981}.ask{color:#f23645}
.mid{background:#2a2e39;color:#fff}
.bigAsk{background:#f23645;color:#fff}
.bigBid{background:#089981;color:#fff}
</style>
<div id="top"><b>SYMBOLX</b><span>TFX</span>
<span id="ohlc">O H L C</span><span id="tape"></span></div>
<div id="wrap">
<div id="chartBox"><div id="chart"></div>
<canvas id="wallCanvas"></canvas></div>
<div id="book">
<h3 style="text-align:center;margin:6px">ORDER BOOK</h3>
<div id="wall">Loading</div>
<table><tr><th>BID</th><th>PRICE</th><th>ASK</th></tr>
<tbody id="rows"></tbody></table></div></div>
<script src="https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js"></script>
<script>
const chartBox=document.getElementById('chartBox');
const chart=LightweightCharts.createChart(
 document.getElementById('chart'),
 {layout:{background:{color:'#131722'},
  textColor:'#d1d4dc',fontFamily:'Trebuchet MS'},
  grid:{vertLines:{color:'#1e222d'},
        horzLines:{color:'#1e222d'}},
  crosshair:{mode:0,
   vertLine:{color:'#758696',labelBackgroundColor:'#363a45'},
   horzLine:{color:'#758696',labelBackgroundColor:'#363a45'}},
  rightPriceScale:{borderColor:'#2a2e39'},
  timeScale:{borderColor:'#2a2e39',timeVisible:true,
   secondsVisible:false}});
const s=chart.addCandlestickSeries({upColor:'#089981',
 downColor:'#f23645',borderVisible:false,
 wickUpColor:'#089981',wickDownColor:'#f23645'});
const v=chart.addHistogramSeries({priceScaleId:''});
chart.priceScale('').applyOptions(
 {scaleMargins:{top:0.85,bottom:0}});
s.setData(CANDLESX);v.setData(VOLUMESX);
s.setMarkers(MARKERSX);
LINESX.forEach(l=>s.createPriceLine({price:l.price,
 color:l.color,lineWidth:1,lineStyle:2,title:l.title}));
chart.timeScale().fitContent();
let walls=[];let candidates={};let bubbles=[];
let lastTradeId=0;let lastMid=0;
function fmt(n){return n>=100?n.toFixed(0):n.toFixed(1);}
function median(a){
 let b=[...a].sort((x,y)=>x-y);
 return b[Math.floor(b.length/2)]||0;
}
function wallAllowed(side){
 if(side==="BID")return "BIDWALLONX"==="1";
 return "ASKWALLONX"==="1";
}
function trackWall(side,price,size,med,mid){
 if(!wallAllowed(side)||!price||size<=0)return;
 let now=Date.now();
 Object.keys(candidates).forEach(k=>{
  if(now-candidates[k].last>5000)delete candidates[k];
 });
 if(size<med*4)return;
 let active=walls.find(w=>w.side===side&&w.status==="ACTIVE");
 if(active&&Math.abs(price-active.price)<=BUCKETX*3){
  active.price=price;active.size=size;
  active.peak=Math.max(active.peak,size);
  active.lastSeen=now;return;
 }
 let key=side+"-"+Math.round(price/BUCKETX);
 if(!candidates[key])
  candidates[key]={count:0,first:now,last:now};
 candidates[key].count++;candidates[key].last=now;
 if(candidates[key].count<3)return;
 walls=walls.filter(w=>!(w.side===side&&
  (w.status==="ACTIVE"||
   Math.abs(w.price-price)<=BUCKETX*3)));
 walls.push({side:side,price:price,size:size,peak:size,
  absorbed:0,startTime:candidates[key].first,lastSeen:now,
  endTime:null,removeAt:null,status:"ACTIVE"});
 walls=walls.slice(-8);
}
function makeBubble(w){
 if("BUBBLEONX"!=="1")return;
 let now=Date.now();
 let old=bubbles.find(b=>b.side===w.side&&
  Math.abs(b.price-w.price)<=BUCKETX*2&&
  now-b.time<60000);
 if(old){old.amount=w.absorbed;old.time=now;return;}
 bubbles.push({side:w.side,price:w.price,
  amount:w.absorbed,time:now});
 bubbles=bubbles.slice(-10);
}
function checkWalls(B,A,mid){
 let now=Date.now();
 walls.forEach(w=>{
  if(w.status!=="ACTIVE")return;
  if(now-w.startTime<5000)return;
  let book=w.side==="BID"?B:A;
  let sizeNow=0;
  Object.keys(book).forEach(k=>{
   if(Math.abs(+k-w.price)<=BUCKETX*2)
    sizeNow=Math.max(sizeNow,book[k]);
  });
  let reached=Math.abs(mid-w.price)<=BUCKETX;
  if(reached&&w.absorbed>w.peak*0.2)makeBubble(w);
  if(reached){
   w.status="TESTED";w.endTime=now;
   w.removeAt=now+5*60*1000;
  }else if(sizeNow<w.peak*0.3){
   w.status="SPOOF";w.endTime=now;
   w.removeAt=now+5*60*1000;
  }else{w.size=sizeNow;w.lastSeen=now;}
 });
 walls=walls.filter(w=>!w.removeAt||now<w.removeAt);
}
function drawWalls(){
 const cv=document.getElementById('wallCanvas');
 const wpx=chartBox.clientWidth;
 const hpx=chartBox.clientHeight;
 cv.width=wpx;cv.height=hpx;
 const ctx=cv.getContext('2d');
 ctx.clearRect(0,0,wpx,hpx);
 let now=Date.now();let drawn={};
 walls.forEach(w=>{
  if(!wallAllowed(w.side))return;
  if(w.status==="ACTIVE"&&drawn[w.side])return;
  if(w.status==="ACTIVE")drawn[w.side]=1;
  let y=s.priceToCoordinate(w.price);
  if(y===null||y<0||y>hpx)return;
  let endSec=(w.endTime||now)/1000+7200;
  let x2=chart.timeScale().timeToCoordinate(endSec);
  if(x2===null)x2=wpx-75;
  x2=Math.min(x2,wpx-75);
  let x1=chart.timeScale().timeToCoordinate(
   w.startTime/1000+7200);
  if(x1===null||x2-x1<140)x1=Math.max(0,x2-160);
  let col=w.side==="BID"?"#089981":"#f23645";
  ctx.save();
  ctx.globalAlpha=w.status==="ACTIVE"?0.95:0.4;
  ctx.strokeStyle=col;ctx.lineWidth=4;ctx.lineCap="round";
  if(w.status==="SPOOF")ctx.setLineDash([8,6]);
  ctx.beginPath();ctx.moveTo(x1,y);ctx.lineTo(x2,y);ctx.stroke();
  ctx.setLineDash([]);
  ctx.font="bold 11px Arial";ctx.fillStyle=col;
  ctx.textAlign="center";
  ctx.fillText(fmt(w.size),(x1+x2)/2,y-6);
  ctx.restore();
 });
 if("BUBBLEONX"!=="1")return;
 bubbles.forEach(b=>{
  let y=s.priceToCoordinate(b.price);
  if(y===null)return;
  let x=chart.timeScale().timeToCoordinate(b.time/1000+7200);
  if(x===null)x=wpx-110;
  x=Math.min(x,wpx-90);
  let r=Math.max(14,Math.min(30,10+Math.sqrt(b.amount)*3));
  let col=b.side==="BID"?"#089981":"#f23645";
  ctx.save();
  ctx.globalAlpha=0.75;ctx.fillStyle=col;
  ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill();
  ctx.globalAlpha=1;ctx.fillStyle="#fff";
  ctx.font="bold 11px Arial";ctx.textAlign="center";
  ctx.fillText(fmt(b.amount),x,y+4);
  ctx.restore();
 });
}
chart.timeScale().subscribeVisibleTimeRangeChange(drawWalls);
chart.subscribeCrosshairMove(drawWalls);
setInterval(drawWalls,500);
async function uc(){try{let c;
 if("SOURCEX"==="binance"){
  let u="https://data-api.binance.vision/api/v3/klines";
  u+="?symbol=CODEX&interval=TFX&limit=2";
  let d=await(await fetch(u)).json();let k=d[d.length-1];
  c={time:k[0]/1000+7200,open:+k[1],high:+k[2],low:+k[3],
     close:+k[4],vol:+k[5]};
 }else{
  let u="https://www.okx.com/api/v5/market/candles";
  u+="?instId=CODEX&bar=TFX&limit=2";
  let d=(await(await fetch(u)).json()).data[0];
  c={time:+d[0]/1000+7200,open:+d[1],high:+d[2],low:+d[3],
     close:+d[4],vol:+d[5]};
 }
 s.update(c);
 v.update({time:c.time,value:c.vol,
  color:c.close>=c.open?'#089981':'#f23645'});
 document.getElementById('ohlc').innerText=
  "O "+c.open+"  H "+c.high+"  L "+c.low+
  "  C "+c.close+"  Vol "+fmt(c.vol);
}catch(e){}}
async function ut(){
 try{let trades=[];
  if("SOURCEX"==="binance"){
   let u="https://data-api.binance.vision/api/v3/aggTrades";
   u+="?symbol=CODEX&limit=100";
   let d=await(await fetch(u)).json();
   d.forEach(t=>{
    if(t.a<=lastTradeId)return;
    lastTradeId=t.a;
    trades.push({price:+t.p,qty:+t.q,
     side:t.m?"SELL":"BUY"});
   });
  }else{
   let u="https://www.okx.com/api/v5/market/trades";
   u+="?instId=CODEX&limit=100";
   let d=(await(await fetch(u)).json()).data;
   d.reverse().forEach(t=>{
    let id=+t.tradeId;
    if(id<=lastTradeId)return;
    lastTradeId=id;
    trades.push({price:+t.px,qty:+t.sz,
     side:t.side.toUpperCase()});
   });
  }
  let buy=0,sell=0;
  trades.forEach(t=>{
   if(t.side==="BUY")buy+=t.qty;else sell+=t.qty;
   walls.forEach(w=>{
    if(w.status!=="ACTIVE")return;
    if(Math.abs(t.price-w.price)>BUCKETX*2)return;
    if(w.side==="BID"&&t.side==="SELL")
     w.absorbed+=t.qty;
    if(w.side==="ASK"&&t.side==="BUY")
     w.absorbed+=t.qty;
    if(w.absorbed>w.peak*0.2)makeBubble(w);
   });
  });
  if(trades.length)
   document.getElementById('tape').innerText=
    "Tape Buy "+fmt(buy)+" Sell "+fmt(sell);
  drawWalls();
 }catch(e){}
}
async function ub(){
 try{let bids,asks;
  if("SOURCEX"==="binance"){
   let u="https://data-api.binance.vision/api/v3/depth";
   u+="?symbol=CODEX&limit=100";
   let d=await(await fetch(u)).json();
   bids=d.bids;asks=d.asks;
  }else{
   let u="https://www.okx.com/api/v5/market/books";
   u+="?instId=CODEX&sz=100";
   let d=(await(await fetch(u)).json()).data[0];
   bids=d.bids;asks=d.asks;
  }
  if(!bids.length||!asks.length)return;
  let B={},A={},bkt=BUCKETX;
  bids.forEach(x=>{let p=Math.floor(+x[0]/bkt)*bkt;
   B[p]=(B[p]||0)+(+x[1]);});
  asks.forEach(x=>{let p=Math.ceil(+x[0]/bkt)*bkt;
   A[p]=(A[p]||0)+(+x[1]);});
  let mid=(+bids[0][0]+ +asks[0][0])/2;
  lastMid=mid;checkWalls(B,A,mid);
  let maxBid=Math.max(...Object.values(B),0);
  let maxAsk=Math.max(...Object.values(A),0);
  let wallBid=+Object.keys(B).find(k=>B[k]===maxBid);
  let wallAsk=+Object.keys(A).find(k=>A[k]===maxAsk);
  trackWall("BID",wallBid,maxBid,
   median(Object.values(B)),mid);
  trackWall("ASK",wallAsk,maxAsk,
   median(Object.values(A)),mid);
  drawWalls();
  if("DISPLAYX"==="none")return;
  document.getElementById('wall').innerText=
   fmt(maxBid)+" @ "+wallBid+" | "+fmt(maxAsk)+" @ "+wallAsk;
  let rows='';
  for(let i=7;i>=-7;i--){
   let p=Math.round(mid/bkt)*bkt+i*bkt;
   let b=B[p]||0,a=A[p]||0;
   let bc=(b===maxBid&&b>0)?'bigBid':'bid';
   let ac=(a===maxAsk&&a>0)?'bigAsk':'ask';
   let mc=Math.abs(p-mid)<bkt?'mid':'';
   rows+='<tr><td class="'+bc+'">'+(b?fmt(b):'');
   rows+='</td><td class="'+mc+'">'+p.toLocaleString();
   rows+='</td><td class="'+ac+'">'+(a?fmt(a):'');
   rows+='</td></tr>';
  }
  document.getElementById('rows').innerHTML=rows;
 }catch(e){}
}
setInterval(uc,2000);setInterval(ub,1000);
setInterval(ut,2000);uc();ub();ut();
</script>
"""
html=html.replace("WIDTHX",width)
html=html.replace("DISPLAYX",display)
html=html.replace("BIDWALLONX",bidWallOn)
html=html.replace("ASKWALLONX",askWallOn)
html=html.replace("BUBBLEONX",bubbleOn)
html=html.replace("SYMBOLX",symbol)
html=html.replace("CANDLESX",json.dumps(candles))
html=html.replace("VOLUMESX",json.dumps(volumes))
html=html.replace("MARKERSX",json.dumps(markerList))
html=html.replace("LINESX",json.dumps(lines))
html=html.replace("SOURCEX",source)
html=html.replace("CODEX",code)
html=html.replace("TFX",liveTf)
html=html.replace("BUCKETX",str(bucket))
components.html(html,height=700)
st.caption("BUY/SELL Entry SL TP only for high probability. Green segment/bubble = BID absorbed. Red = ASK absorbed.")
st.subheader("Prediction Panel M5 M15 H1")
st.caption("Only ★ LIKELY TAP OB. Trade taken on tap into Entry zone, confirm engulfing + wall + bubble")
prows=[]
for s in likelyObs:
 side = "BUY" if s["dir"]=="BULLISH" else "SELL"
 high = "YES 🔥" if any(t["signal"] is s for t in trades) else "NO, WAIT"
 prows.append([side,s["tf"],s["day"],
  str(s["tap"])+"%",str(s["prob"])+"%",
  f"{s['ratio']:.2f}x",round(s["entry"],2),
  round(s["sl"],2),round(s["tpPrice"],2),
  s["tpName"],"1:"+str(round(s["rr"],1)),high])
if prows:
 st.dataframe(pd.DataFrame(prows,columns=["Signal","TF","Day",
  "Tap %","Reversal %","Vol Ratio","Entry","SL / Invalid",
  "TP Target","TP Level","RR","High Prob Trade"]))
else:
 st.write("No likely tap OB on M5 M15 H1 yet")
st.subheader("Volume Per Candlestick and OB Vol Ratio")
st.caption(f"Last 12 {tf} candles | Vol Ratio = Engulfing volume / OB volume")
vrows=[]
last12 = df.tail(12).iloc[::-1]
for t,r in last12.iterrows():
 vrows.append([t.strftime("%d %b %H:%M"),
  "GREEN" if r["Close"]>=r["Open"] else "RED",
  round(float(r["Volume"]),2),
  round(float(r["BuyVolume"]),2),
  round(float(r["SellVolume"]),2),
  str(int(r["BuyVolume"]/r["Volume"]*100 if r["Volume"] else 50))+"%"])
st.dataframe(pd.DataFrame(vrows,columns=["Candle Time",
 "Direction","Volume Traded","Buy Volume","Sell Volume","Buy %"]))
orows=[]
for s in [x for x in allSignals if x["kind"]=="OB"][:10]:
 orows.append(["★" if s["likely"] else "",s["tf"],s["dir"],
  s["time"].strftime("%d %b %H:%M"),
  round(s["obVol"],2),round(s["engVol"],2),
  f"{s['ratio']:.2f}x",str(s["tap"])+"%",
  str(s["prob"])+"%"])
if orows:
 st.dataframe(pd.DataFrame(orows,columns=["Likely","TF",
  "Direction","OB Time","OB Volume","Engulfing Volume",
  "Vol Ratio","Tap %","Reversal %"]))
else:
 st.write("No valid OB with ratio above 1.0x found yet")
st.subheader("Valid Order Blocks and Engulfing Table M5 M15 H1")
rows=[]
for s in allSignals:
 rows.append(["★" if s["likely"] else "",s["day"],s["tf"],
  s["kind"],s["dir"],s["time"].strftime("%d %b %H:%M"),
  s["score"],f"{s['ratio']:.2f}x",str(s["tap"])+"%",
  str(s["prob"])+"%",s["touches"],round(s["vol"],2),
  str(int(s["buyPct"]))+"%",
  round(price-(s["high"]+s["low"])/2,2)])
cols=["Likely","Day","TF","Type","Direction","Time Formed",
      "Score","Vol Ratio","Tap %","Reversal %","Touches",
      "Volume","Buy %","Dist From Price"]
if rows:
 st.dataframe(pd.DataFrame(rows,columns=cols))
else:
 st.write("No valid OB or Engulfing found yet")
st.subheader("Levels Table")
rows=[]
for l in sorted(levels,key=lambda z:abs(z["dist"])):
 rows.append([l["type"],round(l["price"],2),
  round(l["dist"],2),round(l["vol"],2),
  str(int(l["buy"]))+"%",
  l["start"].strftime("%d %b %H:%M"),
  l["peak"].strftime("%d %b %H:%M"),
  "VALID" if l["valid"] else "INVALID"])
st.dataframe(pd.DataFrame(rows,columns=["Level","Price",
 "Distance","Volume","Buy %","Started","Peak","Status"]))