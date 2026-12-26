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
c1,c2,c3 = st.columns([4,2,1])
symbol = c1.selectbox("Symbol", list(SYMBOLS))
tf = c2.selectbox("TF", ["M1","M5","M15","H1"], index=1)
with c3:
 st.write("")
 with st.popover("Menu"):
  showBook = st.checkbox("Order Book", True)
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
  p = {"instId":code,"bar":TF[t],"limit":"300"}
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
 return df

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
 if bias=="BULLISH":
  st.success(f"SIGNAL UP to {nextUp['type']} {nextUp['price']:,.2f}")
 if bias=="BEARISH":
  st.error(f"SIGNAL DOWN to {nextDown['type']} {nextDown['price']:,.2f}")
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
 volQ = float(view["Volume"].quantile(0.75))
 for i in range(1,len(view)):
  t = view.index[i]
  if t.date() != wantDate: continue
  p = view.iloc[i-1]; c = view.iloc[i]
  if showOb and i < len(view)-0:
   bullOb = (p["Close"]<p["Open"] and c["Close"]>c["Open"] and
             c["Body"]>avg.iloc[i]*1.5 and c["Close"]>p["High"])
   bearOb = (p["Close"]>p["Open"] and c["Close"]<c["Open"] and
             c["Body"]>avg.iloc[i]*1.5 and c["Close"]<p["Low"])
   if bullOb or bearOb:
    after = view.iloc[i+1:]
    touches = int(((after["Low"]<=p["High"])&
                   (after["High"]>=p["Low"])).sum())
    score = 0
    if p["Volume"]>=volQ or c["Volume"]>=volQ: score+=1
    if nearLevel((p["High"]+p["Low"])/2): score+=1
    if c["Body"]>avg.iloc[i]*2: score+=1
    if touches<=1: score+=1
    if score>=3:
     out.append({"day":dayLabel,"tf":tfLabel,"kind":"OB",
      "dir":"BULLISH" if bullOb else "BEARISH",
      "time":view.index[i-1],"high":float(p["High"]),
      "low":float(p["Low"]),"close":float(c["Close"]),
      "score":str(score)+"/4","touches":touches,
      "vol":float(c["Volume"]),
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
      "touches":0,"vol":float(c["Volume"]),
      "buyPct":float(c["BuyVolume"]/c["Volume"]*100 if c["Volume"] else 50)})
 return out

allSignals = []
for t in ["M1","M5","M15","H1"]:
 allSignals += scan(data[t],t,"Today",todayDate)
if prevDate:
 for t in ["M15","H1"]:
  allSignals += scan(data[t],t,"PrevDay",prevDate)
allSignals = sorted(allSignals,key=lambda z:z["time"],reverse=True)
chartSignals = [s for s in allSignals
                if s["day"]=="Today" and s["tf"]==tf]

view = df.tail(200).copy()
candles=[]; volumes=[]
for t,r in view.iterrows():
 ts=int(t.timestamp())
 candles.append({"time":ts,"open":float(r["Open"]),
  "high":float(r["High"]),"low":float(r["Low"]),
  "close":float(r["Close"])})
 col="#00c896" if r["Close"]>=r["Open"] else "#ff2e4d"
 volumes.append({"time":ts,"value":float(r["Volume"]),"color":col})
lines=[]
for l in valid:
 col="#4d7cff"
 if "POC" in l["type"]: col="#ff2e4d"
 if "HVN" in l["type"]: col="#ffb300"
 if "LVN" in l["type"]: col="#ff4dff"
 lines.append({"price":float(l["price"]),"color":col,
  "title":l["type"]+" "+str(int(l["price"]))+" | "+
          str(int(l["vol"]))+" | "+str(int(l["buy"]))+"%"})
for s in chartSignals:
 if s["kind"]=="OB":
  col="#00c896" if s["dir"]=="BULLISH" else "#ff2e4d"
  title=s["dir"]+" OB VALID "+s["score"]
  lines.append({"price":s["high"],"color":col,"title":title+" top"})
  lines.append({"price":s["low"],"color":col,"title":title+" bottom"})
markers={}
maxTime=view["Volume"].idxmax(); mc=view.loc[maxTime]
side="SOLD" if mc["SellVolume"]>mc["BuyVolume"] else "BOUGHT"
if source!="binance": side=""
ts=int(maxTime.timestamp())
markers[ts]={"time":ts,"position":"aboveBar","color":"#ffd700",
 "shape":"arrowDown","text":"MAX "+str(int(mc["Volume"]))+" "+side}
for s in chartSignals:
 ts=int(s["time"].timestamp())
 isBull=s["dir"]=="BULLISH"
 label="✓ OB "+s["score"] if s["kind"]=="OB" else "✓ ENG "+s["score"]
 markers[ts]={"time":ts,
  "position":"aboveBar",
  "color":"#00ff88" if isBull else "#ff0066",
  "shape":"arrowDown" if isBull else "arrowDown",
  "text":label}
markerList=[markers[k] for k in sorted(markers)]
bucket=10
if "GOLD" in symbol or "ETH" in symbol: bucket=1
if "US" in symbol: bucket=5
display="flex" if showBook else "none"
width="62%" if showBook else "100%"
html="""
<style>body{margin:0;background:#000;color:#fff;font-family:Arial}
#wrap{display:flex;gap:6px}#chart{width:WIDTHX;height:650px}
#book{display:DISPLAYX;flex-direction:column;width:38%;
height:650px;background:#0a0a0a;border:1px solid #222}
#wall{text-align:center;font-size:12px;padding:4px;background:#111}
table{width:100%;font-size:13px}td,th{padding:5px;text-align:center}
.bid{color:#00c896}.ask{color:#ff2e4d}.mid{background:#222}
.bigAsk{background:#ff2e4d;color:#fff}.bigBid{background:#00c896;color:#000}
</style><div id="wrap"><div id="chart"></div><div id="book">
<h3 style="text-align:center">ORDER BOOK LIVE</h3>
<div id="wall">Loading wall</div>
<table><tr><th>BID</th><th>PRICE</th><th>ASK</th></tr>
<tbody id="rows"></tbody></table></div></div>
<script src="https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js"></script>
<script>
const chart=LightweightCharts.createChart(
 document.getElementById('chart'),
 {layout:{background:{color:'#000'},textColor:'#ccc'},
  grid:{vertLines:{color:'#111'},horzLines:{color:'#111'}},
  timeScale:{timeVisible:true}});
const s=chart.addCandlestickSeries({upColor:'#00c896',
 downColor:'#ff2e4d',borderVisible:false,
 wickUpColor:'#00c896',wickDownColor:'#ff2e4d'});
const v=chart.addHistogramSeries({priceScaleId:''});
chart.priceScale('').applyOptions({scaleMargins:{top:0.85,bottom:0}});
s.setData(CANDLESX);v.setData(VOLUMESX);s.setMarkers(MARKERSX);
LINESX.forEach(l=>s.createPriceLine({price:l.price,
 color:l.color,lineWidth:2,title:l.title}));
chart.timeScale().fitContent();
async function uc(){try{let c;
 if("SOURCEX"==="binance"){
  let u="https://data-api.binance.vision/api/v3/klines";
  u+="?symbol=CODEX&interval=TFX&limit=2";
  let d=await(await fetch(u)).json();let k=d[1];
  c={time:k[0]/1000,open:+k[1],high:+k[2],low:+k[3],
     close:+k[4],vol:+k[5]};
 }else{
  let u="https://www.okx.com/api/v5/market/candles";
  u+="?instId=CODEX&bar=TFX&limit=2";
  let d=(await(await fetch(u)).json()).data[0];
  c={time:+d[0]/1000,open:+d[1],high:+d[2],low:+d[3],
     close:+d[4],vol:+d[5]};
 }
 s.update(c);v.update({time:c.time,value:c.vol});
}catch(e){}}
let prevWall=null;
async function ub(){
 if("DISPLAYX"==="none")return;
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
  let B={},A={},bkt=BUCKETX;
  bids.forEach(x=>{let p=Math.floor(+x[0]/bkt)*bkt;
   B[p]=(B[p]||0)+(+x[1]);});
  asks.forEach(x=>{let p=Math.ceil(+x[0]/bkt)*bkt;
   A[p]=(A[p]||0)+(+x[1]);});
  let mid=(+bids[0][0]+ +asks[0][0])/2;
  let maxBid=Math.max(...Object.values(B),0);
  let maxAsk=Math.max(...Object.values(A),0);
  let wallBid=Object.keys(B).find(k=>B[k]===maxBid);
  let wallAsk=Object.keys(A).find(k=>A[k]===maxAsk);
  let txt=maxAsk>maxBid?
   "SELL wall "+maxAsk.toFixed(1)+" at "+wallAsk:
   "BUY wall "+maxBid.toFixed(1)+" at "+wallBid;
  if(prevWall&&prevWall!==txt)txt+=" WALL MOVED?";
  prevWall=txt;
  document.getElementById('wall').innerText=txt;
  let rows='';
  for(let i=7;i>=-7;i--){
   let p=Math.round(mid/bkt)*bkt+i*bkt;
   let b=B[p]||0,a=A[p]||0;
   let bc=(b===maxBid&&b>0)?'bigBid':'bid';
   let ac=(a===maxAsk&&a>0)?'bigAsk':'ask';
   let mc2=Math.abs(p-mid)<bkt?'mid':'';
   rows+='<tr><td class="'+bc+'">'+(b?b.toFixed(1):'');
   rows+='</td><td class="'+mc2+'">'+p.toLocaleString();
   rows+='</td><td class="'+ac+'">'+(a?a.toFixed(1):'');
   rows+='</td></tr>';
  }
  document.getElementById('rows').innerHTML=rows;
 }catch(e){}
}
setInterval(uc,2000);setInterval(ub,1000);uc();ub();
</script>
"""
html=html.replace("WIDTHX",width)
html=html.replace("DISPLAYX",display)
html=html.replace("CANDLESX",json.dumps(candles))
html=html.replace("VOLUMESX",json.dumps(volumes))
html=html.replace("MARKERSX",json.dumps(markerList))
html=html.replace("LINESX",json.dumps(lines))
html=html.replace("SOURCEX",source)
html=html.replace("CODEX",code)
html=html.replace("TFX",TF[tf])
html=html.replace("BUCKETX",str(bucket))
components.html(html,height=670)
st.caption("✓ tick on top = valid OB / Engulfing today on selected TF")

st.subheader("Valid Order Blocks and Engulfing Table")
st.caption("Today: M1 M5 M15 H1 | PrevDay: M15 H1 only")
rows=[]
for s in allSignals:
 rows.append([s["day"],s["tf"],s["kind"],s["dir"],
  s["time"].strftime("%d %b %H:%M"),
  round(s["low"],2),round(s["high"],2),
  round(s["close"],2),s["score"],s["touches"],
  round(s["vol"],2),str(int(s["buyPct"]))+"%",
  round(price-s["close"],2)])
cols=["Day","TF","Type","Direction","Time Formed","Low","High",
      "Close","Score","Touches","Volume","Buy %","Dist From Price"]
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