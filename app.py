import streamlit as st
import requests
import numpy as np
import pandas as pd
import json
import io
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import streamlit.components.v1 as components
st.set_page_config(layout="wide")
st.markdown("""<style>
.block-container{padding:0.5rem 0.5rem}
div[data-testid="stDataFrame"]{font-size:12px}
</style>""",unsafe_allow_html=True)
U = chr(95)
toDatetime = getattr(pd,"to"+U+"datetime")
SYMBOLS = {
 "BTCUSD":("binance","BTCUSDT"),
 "ETHUSD":("binance","ETHUSDT"),
 "GOLD-PAXG":("binance","PAXGUSDT"),
 "US100":("okx","US100-USDT-SWAP"),
 "US30":("okx","US30-USDT-SWAP")}
TF = {"M5":"5m","M15":"15m","H1":"1h"}
TFOKX = {"M5":"5m","M15":"15m","H1":"1H"}
c1,c2 = st.columns([3,1])
symbol = c1.selectbox("Symbol",list(SYMBOLS))
tf = c2.selectbox("TF",["M5","M15","H1"],index=0)
with st.popover("Menu"):
 showBook = st.checkbox("Order Book",False)
 showWall = st.checkbox("Walls + Absorption",True)
 showLiq = st.checkbox("Liquidation + Whale bubble",True)
 onlyLikely = st.checkbox("Only likely tap OB",True)
 showGex = st.checkbox("GEX Graph",True)
 showVP = st.checkbox("Volume Profile Visible Range",True)
 showFixedVP = st.checkbox("Volume Profile Fixed Range Today",True)
source,code = SYMBOLS[symbol]
isGold = "GOLD" in symbol

def money(x):
 if abs(x)>=1e9: return f"${x/1e9:+.2f}B"
 return f"${x/1e6:+.0f}M"

def getData(t):
 if source=="binance":
  d = requests.get("https://data-api.binance.vision/api/v3/klines",
   params={"symbol":code,"interval":TF[t],"limit":1000},
   timeout=10).json()
  if not isinstance(d,list) or not d:
   raise ValueError("Binance no data "+str(d)[:120])
  cols=["time","Open","High","Low","Close","Volume",
        "ct","qv","tr","BuyVolume","bq","i"]
  df=pd.DataFrame(d,columns=cols)
 else:
  r=requests.get("https://www.okx.com/api/v5/market/candles",
   params={"instId":code,"bar":TFOKX[t],"limit":"300"},
   timeout=10).json()
  if not r.get("data"):
   raise ValueError("OKX no data "+str(r)[:120])
  cols=["time","Open","High","Low","Close","Volume","a","b","c"]
  df=pd.DataFrame(r["data"][::-1],columns=cols)
  vol=df["Volume"].astype(float)
  rng=(df["High"].astype(float)-df["Low"].astype(float)).replace(0,1)
  buyFrac=((df["Close"].astype(float)-df["Low"].astype(float))/rng).clip(0.05,0.95)
  df["BuyVolume"]=vol*buyFrac
 df["time"]=toDatetime(df["time"].astype(float),unit="ms",utc=True)
 df=getattr(df,"set"+U+"index")("time")
 df=getattr(df,"tz"+U+"convert")("Africa/Johannesburg")
 for col in ["Open","High","Low","Close","Volume","BuyVolume"]:
  df[col]=df[col].astype(float)
 df["SellVolume"]=df["Volume"]-df["BuyVolume"]
 df["Delta"]=df["BuyVolume"]-df["SellVolume"]
 return df[~df.index.duplicated(keep="last")].sort_index()

def levelsOf(frame,label):
 hist,edges=np.histogram(frame["Close"],bins=60,
                         weights=frame["Volume"])
 centers=(edges[:-1]+edges[1:])/2
 poc=int(np.argmax(hist)); lo=hi=poc; vol=hist[poc]
 while vol<hist.sum()*0.70 and (lo>0 or hi<59):
  up=hist[hi+1] if hi<59 else -1
  dn=hist[lo-1] if lo>0 else -1
  if up>=dn: hi+=1; vol+=hist[hi]
  else: lo-=1; vol+=hist[lo]
 return [{"type":label+" POC","price":float(centers[poc])},
         {"type":label+" VAH","price":float(centers[hi])},
         {"type":label+" VAL","price":float(centers[lo])}]

def profileOf(frame,bins=40):
 if len(frame)==0: return []
 lo=float(frame["Low"].min()); hi=float(frame["High"].max())
 if hi<=lo: return []
 step=(hi-lo)/bins
 buy=[0.0]*bins; sell=[0.0]*bins
 for _,r in frame.iterrows():
  tp=(r["High"]+r["Low"]+r["Close"])/3
  idx=int((tp-lo)/step)
  idx=max(0,min(bins-1,idx))
  buy[idx]+=float(r["BuyVolume"])
  sell[idx]+=float(r["SellVolume"])
 total=[buy[i]+sell[i] for i in range(bins)]
 poc=int(max(range(bins),key=lambda i:total[i]))
 out=[]
 for i in range(bins):
  if total[i]<=0: continue
  out.append({"price":lo+step*(i+0.5),
   "buy":buy[i],"sell":sell[i],"poc":i==poc})
 return out

@st.cache_data(ttl=300,show_spinner=False)
def stooq(sym):
 try:
  r=requests.get("https://stooq.com/q/l/",
   params={"s":sym,"f":"sd2t2ohlcv","h":"","e":"csv"},
   timeout=8)
  d=pd.read_csv(io.StringIO(r.text))
  row=d.iloc[0]
  return float(row["Open"]),float(row["Close"])
 except Exception:
  return None,None

@st.cache_data(ttl=300,show_spinner=False)
def goldData():
 g={"dxy":None,"dxyChg":0,"xau":None,
    "yield10":None,"silverChg":0}
 o,c=stooq("^dxy")
 if c: g["dxy"]=c; g["dxyChg"]=(c-o)/o*100 if o else 0
 o,c=stooq("xauusd")
 if c: g["xau"]=c
 o,c=stooq("xagusd")
 if c and o: g["silverChg"]=(c-o)/o*100
 try:
  txt=requests.get(
   "https://fred.stlouisfed.org/graph/fredgraph.csv",
   params={"id":"DGS10"},timeout=8).text
  d=pd.read_csv(io.StringIO(txt))
  vals=pd.to_numeric(d.iloc[:,1],errors="coerce").dropna()
  if len(vals): g["yield10"]=float(vals.iloc[-1])
 except Exception:
  pass
 return g

@st.cache_data(ttl=600,show_spinner=False)
def getCBOEGEX(ticker):
 try:
  url="https://cdn.cboe.com/api/global/delayed_quotes/options/"+ticker+".json"
  d=requests.get(url,timeout=15,
   headers={"User-Agent":"Mozilla/5.0"}).json()["data"]
  spot=float(d["current_price"])
  today=datetime.now(ZoneInfo("America/New_York")).date()
  parsed=[]
  for o in d["options"]:
   m=re.search(r"(\d{6})([CP])(\d{8})$",o["option"])
   if not m: continue
   exp=datetime.strptime(m.group(1),"%y%m%d").date()
   parsed.append((exp,m.group(2),int(m.group(3))/1000,o))
  if ticker=="_SPX":
   want=today
  else:
   oiByExp={}
   for exp,typ,strike,o in parsed:
    if today<=exp<=today+timedelta(days=21):
     oiByExp[exp]=oiByExp.get(exp,0)+float(o.get("open_interest") or 0)
   if not oiByExp: return None
   want=max(oiByExp,key=lambda k:oiByExp[k])
  maxDist=0.03 if ticker=="_SPX" else 0.04
  callBy={}; putBy={}
  for exp,typ,strike,o in parsed:
   if exp!=want: continue
   if abs(strike-spot)/spot>maxDist: continue
   gamma=float(o.get("gamma") or 0)
   oi=float(o.get("open_interest") or 0)
   if gamma<=0 or oi<=0: continue
   gex=gamma*oi*100*spot*spot*0.01
   book=callBy if typ=="C" else putBy
   book[strike]=book.get(strike,0)+gex
  if not callBy or not putBy: return None
  callTot=sum(callBy.values()); putTot=sum(putBy.values())
  balance=callTot-putTot
  dominant="PUT" if putTot>callTot else "CALL"
  ratio=max(callTot,putTot)/max(min(callTot,putTot),1)
  if dominant=="PUT":
   cands={k:v for k,v in putBy.items() if k<spot}
   target=max(cands,key=lambda k:cands[k]) if cands else None
  else:
   cands={k:v for k,v in callBy.items() if k>spot}
   target=max(cands,key=lambda k:cands[k]) if cands else None
  return {"spot":spot,"callTot":callTot,"putTot":putTot,
   "balance":balance,"dominant":dominant,"ratio":ratio,
   "target":target,"callBy":callBy,"putBy":putBy,
   "expiry":str(want)}
 except Exception:
  return None

try:
 data={t:getData(t) for t in TF}
except Exception as e:
 st.error("Data error: "+str(e)); st.stop()
df=data[tf]; d15=data["M15"]
price=float(df["Close"].iloc[-1])
nowHour=datetime.now(ZoneInfo("Africa/Johannesburg")).hour
today=df.index[-1].date()
days=sorted(set(d15.index.date))
prev=days[-2] if len(days)>=2 else None
levels=levelsOf(d15,"M15")
if prev:
 yday=d15[d15.index.date==prev]
 tod=d15[d15.index.date==today]
 for l in levelsOf(yday,"PrevDay"):
  if not bool(((tod["Low"]<=l["price"])&
               (tod["High"]>=l["price"])).any()):
   l["type"]+=" NAKED"; levels.append(l)
valid=[l for l in levels if abs(price-l["price"])/price<0.03]
pocLevel=[l for l in levels if l["type"]=="M15 POC"]
bias="NEUTRAL"
if pocLevel:
 bias="BULLISH" if price>pocLevel[0]["price"] else "BEARISH"
def nearLevel(p):
 return any(abs(p-l["price"])/price<0.002 for l in valid)

tod15=d15[d15.index.date==today].copy()
tod15["CVD"]=tod15["Delta"].cumsum()
cvd=float(tod15["CVD"].iloc[-1]) if len(tod15) else 0
cvdDiv="NONE"
if len(tod15)>=10:
 recent=tod15.tail(10); before=tod15.iloc[-20:-10]
 if len(recent)>=5 and len(before)>=5:
  if recent["High"].max()>before["High"].max() and \
     recent["CVD"].max()<before["CVD"].max():
   cvdDiv="BEARISH, price HH CVD LH"
  if recent["Low"].min()<before["Low"].min() and \
     recent["CVD"].min()>before["CVD"].min():
   cvdDiv="BULLISH, price LL CVD HL"

@st.cache_data(ttl=120,show_spinner=False)
def getPositioning(source,code):
 pos={"oi":0,"funding":0,"longPct":50,"taker":1,"src":"neutral"}
 try:
  if source=="binance" and code in ["BTCUSDT","ETHUSDT"]:
   b="https://fapi.binance.com"
   oi=requests.get(b+"/futures/data/openInterestHist",
    params={"symbol":code,"period":"5m","limit":12},
    timeout=8).json()
   if len(oi)>=2:
    old=float(oi[0]["sumOpenInterest"])
    pos["oi"]=(float(oi[-1]["sumOpenInterest"])-old)/old*100 if old else 0
   fr=requests.get(b+"/fapi/v1/premiumIndex",
    params={"symbol":code},timeout=8).json()
   pos["funding"]=float(fr["lastFundingRate"])*100
   ls=requests.get(b+"/futures/data/globalLongShortAccountRatio",
    params={"symbol":code,"period":"5m","limit":1},
    timeout=8).json()
   if ls: pos["longPct"]=float(ls[-1]["longAccount"])*100
   tk=requests.get(b+"/futures/data/takerlongshortRatio",
    params={"symbol":code,"period":"5m","limit":1},
    timeout=8).json()
   if tk: pos["taker"]=float(tk[-1]["buySellRatio"])
   pos["src"]="Binance Futures"
  elif source=="okx":
   b="https://www.okx.com"
   fr=requests.get(b+"/api/v5/public/funding-rate",
    params={"instId":code},timeout=8).json()
   if fr.get("data"):
    pos["funding"]=float(fr["data"][0]["fundingRate"])*100
   ccy=code.split("-")[0]
   ls=requests.get(b+"/api/v5/rubik/stat/contracts/long-short-account-ratio",
    params={"ccy":ccy,"period":"5m"},timeout=8).json()
   if ls.get("data"):
    r=float(ls["data"][0][1]); pos["longPct"]=r/(1+r)*100
   pos["src"]="OKX"
 except Exception:
  pass
 return pos
pos=getPositioning(source,code)
gold=goldData() if isGold else None
if gold:
 gold=dict(gold)
 gold["premium"]=price-gold["xau"] if gold["xau"] else 0
gexLabel=None; spxGex=None
if symbol in ["US100","US30"]:
 gexLabel="SPX"; spxGex=getCBOEGEX("_SPX")
elif isGold:
 gexLabel="GLD"; spxGex=getCBOEGEX("GLD")
gexBias="NONE"
gexTarget=None
if spxGex:
 if spxGex["ratio"]>=1.8:
  gexBias="BEARISH" if spxGex["dominant"]=="PUT" else "BULLISH"
 if spxGex["target"]:
  gexTarget=price*spxGex["target"]/spxGex["spot"]
session="Asian chop, lower weight"
if 9<=nowHour<12: session="London, good weight"
if 15<=nowHour<18: session="NY/COMEX, best weight"
st.markdown(f"## {symbol} {price:,.2f} {bias}")
st.caption(f"OI 1h {pos['oi']:+.2f}% | Funding {pos['funding']:+.4f}% | "
 f"Long {pos['longPct']:.0f}% | Taker {pos['taker']:.2f} | "
 f"CVD {cvd:,.0f} | Divergence: {cvdDiv} | {session}")
if gold:
 st.caption(f"GOLD: DXY {gold['dxy']} ({gold['dxyChg']:+.2f}%) | "
  f"US10Y {gold['yield10']}% | XAU spot {gold['xau']} | "
  f"PAXG premium {gold['premium']:+.2f} | "
  f"Silver {gold['silverChg']:+.2f}%")
if gexLabel:
 if spxGex:
  msg=(f"{gexLabel} GEX exp {spxGex['expiry']} "
   f"Balance {money(spxGex['balance'])} | "
   f"Calls {money(spxGex['callTot'])} Puts {money(spxGex['putTot'])} | "
   f"{spxGex['dominant']} dominant {spxGex['ratio']:.1f} to 1 | "
   f"GEX Bias {gexBias}")
  if gexTarget:
   msg+=f" | {gexLabel} Target {spxGex['target']} | {symbol} GEX Target {gexTarget:,.0f}"
  st.caption(msg)
 else:
  st.caption(f"{gexLabel} GEX: no data, weekend/holiday or CBOE delayed empty")

def scan(frame,label,want):
 out=[]; view=frame.copy()
 view["Body"]=(view["Close"]-view["Open"]).abs()
 avg=view["Body"].rolling(20).mean().fillna(view["Body"].mean())
 avgVol=view["Volume"].rolling(20).mean().fillna(view["Volume"].mean())
 for i in range(1,len(view)):
  if view.index[i].date()!=want: continue
  p=view.iloc[i-1]; c=view.iloc[i]
  ratio=float(c["Volume"]/p["Volume"]) if p["Volume"] else 0
  bull=(p["Close"]<p["Open"] and c["Close"]>c["Open"] and
        c["Body"]>avg.iloc[i]*1.5 and c["Close"]>p["High"])
  bear=(p["Close"]>p["Open"] and c["Close"]<c["Open"] and
        c["Body"]>avg.iloc[i]*1.5 and c["Close"]<p["Low"])
  if not (bull or bear): continue
  if ratio<=1.0 or c["Volume"]<=avgVol.iloc[i]: continue
  after=view.iloc[i+1:]
  touches=int(((after["Low"]<=p["High"])&
               (after["High"]>=p["Low"])).sum())
  score=sum([ratio>=1.3,nearLevel((p["High"]+p["Low"])/2),
             c["Body"]>avg.iloc[i]*2,touches<=1])
  if score<2: continue
  fvg=False
  if i+1<len(view):
   n=view.iloc[i+1]
   fvg=bool(n["Low"]>p["High"] and c["Low"]>p["High"]) if bull else bool(n["High"]<p["Low"] and c["High"]<p["Low"])
  out.append({"tf":label,"day":"Today" if want==today else "PrevDay",
   "dir":"BULLISH" if bull else "BEARISH",
   "time":view.index[i-1],"high":float(p["High"]),
   "low":float(p["Low"]),"ratio":ratio,"touches":touches,
   "score":score,"fvg":fvg,"obVol":float(p["Volume"]),
   "engVol":float(c["Volume"]),"likely":False})
 return out

signals=[]
for t in TF: signals+=scan(data[t],t,today)
if prev:
 for t in ["M15","H1"]: signals+=scan(data[t],t,prev)
weight={"M5":10,"M15":18,"H1":25}
for s in signals:
 mid=(s["high"]+s["low"])/2
 dist=abs(price-mid)/price*100
 tap=20+weight[s["tf"]]+s["score"]*5
 tap+=15 if s["ratio"]>=2 else 10 if s["ratio"]>=1.3 else 4
 tap+=20 if s["touches"]==0 else 8 if s["touches"]==1 else -10
 if nearLevel(mid): tap+=15
 if s["fvg"]: tap+=8
 if s["day"]=="PrevDay": tap+=5
 tap+=10 if 0.2<=dist<0.8 else 5 if dist<0.2 else -15 if dist>2 else 0
 if bias==s["dir"]: tap+=5
 if s["dir"]=="BULLISH" and mid>price: tap-=25
 if s["dir"]=="BEARISH" and mid<price: tap-=25
 s["tap"]=int(max(5,min(95,tap)))
 prob=35
 prob+=25 if s["ratio"]>=2 else 18 if s["ratio"]>=1.3 else 8
 prob+=15 if s["touches"]==0 else 5 if s["touches"]==1 else -10
 if nearLevel(mid): prob+=10
 if s["fvg"]: prob+=8
 if 9<=nowHour<12 or 15<=nowHour<18: prob+=5
 if s["dir"]=="BEARISH":
  if pos["funding"]>0.03: prob+=8
  if pos["longPct"]>65: prob+=7
  if pos["taker"]<0.9: prob+=5
  if cvdDiv.startswith("BEARISH"): prob+=10
  if pos["funding"]<-0.03: prob-=8
  if gold and gold["dxyChg"]>0.2: prob+=8
  if gold and gold["dxyChg"]<-0.2: prob-=8
  if gold and gold["silverChg"]<-0.5: prob+=4
  if gexBias=="BEARISH": prob+=12
  if gexBias=="BULLISH": prob-=12
 else:
  if pos["funding"]<-0.03: prob+=8
  if pos["longPct"]<35: prob+=7
  if pos["taker"]>1.1: prob+=5
  if cvdDiv.startswith("BULLISH"): prob+=10
  if pos["funding"]>0.03: prob-=8
  if gold and gold["dxyChg"]<-0.2: prob+=8
  if gold and gold["dxyChg"]>0.2: prob-=8
  if gold and gold["silverChg"]>0.5: prob+=4
  if gexBias=="BULLISH": prob+=12
  if gexBias=="BEARISH": prob-=12
 if abs(pos["oi"])>1: prob+=3
 s["prob"]=int(max(5,min(95,prob)))

likely=[]
bulls=[s for s in signals if s["dir"]=="BULLISH"
       and (s["high"]+s["low"])/2<price]
bears=[s for s in signals if s["dir"]=="BEARISH"
       and (s["high"]+s["low"])/2>price]
for group in [bulls,bears]:
 if group:
  best=max(group,key=lambda z:z["tap"])
  best["likely"]=True; likely.append(best)
trades=[]
for s in likely:
 entry=(s["high"]+s["low"])/2
 if s["dir"]=="BULLISH":
  sl=s["low"]; side="BUY"
  tg=[l for l in valid if l["price"]>entry+abs(entry-sl)]
  target=min(tg,key=lambda z:z["price"]) if tg else None
  tp=target["price"] if target else entry+2*abs(entry-sl)
  tpName=target["type"] if target else "2R"
  if gexTarget and gexBias=="BULLISH" and entry<gexTarget<entry*1.02:
   if abs(gexTarget-entry)/(abs(entry-sl) or 1)>=1.2:
    tp=gexTarget; tpName="GEX TARGET"
 else:
  sl=s["high"]; side="SELL"
  tg=[l for l in valid if l["price"]<entry-abs(sl-entry)]
  target=max(tg,key=lambda z:z["price"]) if tg else None
  tp=target["price"] if target else entry-2*abs(sl-entry)
  tpName=target["type"] if target else "2R"
  if gexTarget and gexBias=="BEARISH" and entry*0.98<gexTarget<entry:
   if abs(entry-gexTarget)/(abs(sl-entry) or 1)>=1.2:
    tp=gexTarget; tpName="GEX TARGET"
 rr=abs(tp-entry)/(abs(entry-sl) or 1)
 s.update({"entry":entry,"sl":sl,"tp":tp,"rr":rr,"tpName":tpName})
 if s["tap"]>=75 and s["prob"]>=70 and s["ratio"]>=1.3 \
    and s["touches"]<=1 and rr>=1.2:
  trades.append({"side":side,"tf":s["tf"],"entry":entry,
   "sl":sl,"tp":tp,"rr":rr,"prob":s["prob"],"signal":s})
for tr in trades:
 st.success(f"🔥 {tr['side']} {tr['tf']} Entry {tr['entry']:,.2f} "
  f"SL {tr['sl']:,.2f} TP {tr['tp']:,.2f} {tr['signal']['tpName']} "
  f"RR 1:{tr['rr']:.1f} Prob {tr['prob']}%")
if likely and not trades:
 for s in likely:
  st.warning(f"★ {s['dir']} OB {s['tf']} Tap {s['tap']}% "
   f"Reversal {s['prob']}% Ratio {s['ratio']:.2f}x WAIT, no high prob trade yet")

view=df.tail(160)
vpVisible=profileOf(view,40) if showVP else []
vpFixed=profileOf(df[df.index.date==today],40) if showFixedVP else []
candles=[]; volumes=[]
for t,r in view.iterrows():
 ts=int(t.timestamp())+7200
 candles.append({"time":ts,"open":float(r["Open"]),
  "high":float(r["High"]),"low":float(r["Low"]),
  "close":float(r["Close"])})
 volumes.append({"time":ts,"value":float(r["Volume"]),
  "color":"#089981" if r["Close"]>=r["Open"] else "#f23645"})
lines=[]
for l in valid:
 lines.append({"price":l["price"],
  "color":"#f23645" if "POC" in l["type"] else "#2962ff",
  "title":l["type"]})
if gexTarget and abs(gexTarget-price)/price<0.03:
 lines.append({"price":gexTarget,"color":"#e040fb",
  "title":f"GEX TARGET {gexBias}"})
draw=[s for s in signals if s["day"]=="Today" and s["tf"]==tf]
if onlyLikely: draw=[s for s in draw if s["likely"]]
for s in likely:
 if s not in draw: draw.append(s)
for s in draw:
 col="#089981" if s["dir"]=="BULLISH" else "#f23645"
 title=(f"★ TAP {s['tap']}% {s['ratio']:.2f}x {s['tf']} OB"
        if s["likely"] else f"{s['dir']} OB {s['ratio']:.2f}x")
 lines.append({"price":s["high"],"color":col,"title":title})
 lines.append({"price":s["low"],"color":col,"title":"OB bottom"})
for tr in trades:
 lines.append({"price":tr["entry"],"color":"#ffffff",
  "title":f"{tr['side']} ENTRY {tr['prob']}%"})
 lines.append({"price":tr["sl"],"color":"#f23645","title":"SL"})
 lines.append({"price":tr["tp"],"color":"#089981",
  "title":f"TP {tr['signal']['tpName']} RR1:{tr['rr']:.1f}"})
viewStart=int(view.index[0].timestamp())+7200
viewEnd=int(view.index[-1].timestamp())+7200
markers={}
for s in draw:
 ts=int(s["time"].timestamp())+7200
 if ts<viewStart or ts>viewEnd: continue
 if ts in markers:
  markers[ts]["text"]+="+OB"
 else:
  markers[ts]={"time":ts,"position":"aboveBar",
   "color":"#089981" if s["dir"]=="BULLISH" else "#f23645",
   "shape":"arrowDown","text":"★OB" if s["likely"] else "OB"}
lastTs=viewEnd
for tr in trades:
 buy=tr["side"]=="BUY"
 markers[lastTs]={"time":lastTs,
  "position":"belowBar" if buy else "aboveBar",
  "color":"#089981" if buy else "#f23645",
  "shape":"arrowUp" if buy else "arrowDown",
  "text":f"{tr['side']} {tr['prob']}%"}
markerList=[markers[k] for k in sorted(markers)]
bucket=10
if "GOLD" in symbol: bucket=1
if symbol in ["US100","US30"]: bucket=5
liveTf=TF[tf] if source=="binance" else TFOKX[tf]
html="""
<style>
body{margin:0;background:#131722;color:#d1d4dc;
font-family:Arial;font-size:12px}
#top{display:flex;gap:10px;flex-wrap:wrap;
background:#1e222d;padding:6px 8px}
#wrap{display:flex;flex-direction:column}
#chartBox{position:relative;width:100%;height:520px}
#chart{width:100%;height:520px}
#wallCanvas{position:absolute;left:0;top:0;
pointer-events:none;z-index:5}
#book{display:DISPLAYX;width:100%;background:#1e222d}
table{width:100%;border-collapse:collapse;text-align:center}
td,th{padding:4px}.bid{color:#089981}.ask{color:#f23645}
.bigBid{background:#089981;color:#fff}
.bigAsk{background:#f23645;color:#fff}
</style>
<div id="top"><b>SYMBOLX TFX</b><span id="ohlc"></span>
<span id="tape"></span><span id="liq"></span></div>
<div id="wrap"><div id="chartBox"><div id="chart"></div>
<canvas id="wallCanvas"></canvas></div>
<div id="book"><div id="wall" style="text-align:center"></div>
<table><tr><th>BID</th><th>PRICE</th><th>ASK</th></tr>
<tbody id="rows"></tbody></table></div></div>
<script src="https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js"></script>
<script>
const box=document.getElementById('chartBox');
const chart=LightweightCharts.createChart(
 document.getElementById('chart'),
 {layout:{background:{color:'#131722'},textColor:'#d1d4dc'},
  grid:{vertLines:{color:'#1e222d'},horzLines:{color:'#1e222d'}},
  timeScale:{timeVisible:true,borderColor:'#2a2e39'},
  rightPriceScale:{borderColor:'#2a2e39'}});
const s=chart.addCandlestickSeries({upColor:'#089981',
 downColor:'#f23645',borderVisible:false,
 wickUpColor:'#089981',wickDownColor:'#f23645'});
const v=chart.addHistogramSeries({priceScaleId:''});
chart.priceScale('').applyOptions({scaleMargins:{top:0.86,bottom:0}});
s.setData(CANDLESX);v.setData(VOLUMESX);s.setMarkers(MARKERSX);
LINESX.forEach(l=>s.createPriceLine({price:l.price,
 color:l.color,lineWidth:1,lineStyle:2,title:l.title}));
chart.timeScale().fitContent();
let walls=[],bubbles=[],liqBubbles=[],cand={},lastId=0;
let cvdLive=0;
const vpVisible=VPVISIBLEX;
const vpFixed=VPFIXEDX;
function fmt(n){return n>=100?n.toFixed(0):n.toFixed(1);}
function median(a){let b=[...a].sort((x,y)=>x-y);
 return b[Math.floor(b.length/2)]||0;}
function track(side,price,size,med){
 if("WALLONX"!=="1"||!price||size<med*4)return;
 let now=Date.now();
 let act=walls.find(w=>w.side===side&&w.status==="ACTIVE");
 if(act&&Math.abs(price-act.price)<=BUCKETX*3){
  act.price=price;act.size=size;
  act.peak=Math.max(act.peak,size);return;}
 let k=side+"-"+Math.round(price/BUCKETX);
 if(!cand[k])cand[k]={n:0,first:now,last:now};
 cand[k].n++;cand[k].last=now;
 Object.keys(cand).forEach(x=>{
  if(now-cand[x].last>5000)delete cand[x];});
 if(cand[k].n<3)return;
 walls=walls.filter(w=>!(w.side===side&&w.status==="ACTIVE"));
 walls.push({side,price,size,peak:size,absorbed:0,
  start:cand[k].first,end:null,remove:null,status:"ACTIVE",
  confirmed:false});
}
function bubble(w){
 let now=Date.now();
 let old=bubbles.find(b=>b.side===w.side&&
  Math.abs(b.price-w.price)<=BUCKETX*2&&now-b.time<60000);
 if(old){old.amount=w.absorbed;old.time=now;return;}
 bubbles.push({side:w.side,price:w.price,
  amount:w.absorbed,time:now});
 bubbles=bubbles.slice(-8);
}
function check(B,A,mid){
 let now=Date.now();
 walls.forEach(w=>{
  if(w.status!=="ACTIVE"||now-w.start<5000)return;
  let book=w.side==="BID"?B:A,sizeNow=0;
  Object.keys(book).forEach(k=>{
   if(Math.abs(+k-w.price)<=BUCKETX*2)
    sizeNow=Math.max(sizeNow,book[k]);});
  if(Math.abs(mid-w.price)<=BUCKETX){
   if(w.absorbed>w.peak*0.2)bubble(w);
   w.status="TESTED";w.end=now;w.remove=now+300000;
  }else if(sizeNow<w.peak*0.3){
   w.status="SPOOF";w.end=now;w.remove=now+300000;
  }else w.size=sizeNow;
 });
 walls=walls.filter(w=>!w.remove||now<w.remove);
}
function draw(){
 const cv=document.getElementById('wallCanvas');
 cv.width=box.clientWidth;cv.height=box.clientHeight;
 const ctx=cv.getContext('2d');
 ctx.clearRect(0,0,cv.width,cv.height);
 function drawProfile(prof,rightOffset,maxWidth,alpha){
  if(!prof||!prof.length)return;
  let maxV=1;
  prof.forEach(p=>{maxV=Math.max(maxV,p.buy+p.sell);});
  prof.forEach(p=>{
   let y=s.priceToCoordinate(p.price);
   if(y===null)return;
   let tot=p.buy+p.sell;
   let w=tot/maxV*maxWidth;
   let buyW=tot?p.buy/tot*w:0;
   let sellW=w-buyW;
   let x=cv.width-70-rightOffset;
   ctx.save();ctx.globalAlpha=alpha;
   ctx.fillStyle=p.poc?"#ffeb3b":"#089981";
   ctx.fillRect(x-buyW,y-2,buyW,4);
   ctx.fillStyle=p.poc?"#ff9800":"#f23645";
   ctx.fillRect(x-buyW-sellW,y-2,sellW,4);
   if(p.poc){
    ctx.globalAlpha=1;ctx.fillStyle="#ffeb3b";
    ctx.font="bold 10px Arial";ctx.textAlign="right";
    ctx.fillText("VP POC",x-w-4,y+3);
   }
   ctx.restore();
  });
 }
 drawProfile(vpVisible,0,110,0.55);
 drawProfile(vpFixed,115,55,0.35);
 let now=Date.now(),seen={};
 walls.forEach(w=>{
  if(w.status==="ACTIVE"&&seen[w.side])return;
  if(w.status==="ACTIVE")seen[w.side]=1;
  let y=s.priceToCoordinate(w.price);
  if(y===null)return;
  let x2=chart.timeScale().timeToCoordinate((w.end||now)/1000+7200);
  if(x2===null)x2=cv.width-70;
  x2=Math.min(x2,cv.width-70);
  let x1=chart.timeScale().timeToCoordinate(w.start/1000+7200);
  if(x1===null||x2-x1<120)x1=Math.max(0,x2-140);
  let col=w.side==="BID"?"#089981":"#f23645";
  ctx.save();ctx.globalAlpha=w.status==="ACTIVE"?0.95:0.4;
  ctx.strokeStyle=col;ctx.lineWidth=4;ctx.lineCap="round";
  if(w.status==="SPOOF")ctx.setLineDash([8,6]);
  ctx.beginPath();ctx.moveTo(x1,y);ctx.lineTo(x2,y);ctx.stroke();
  ctx.setLineDash([]);ctx.fillStyle=col;
  ctx.font="bold 11px Arial";ctx.textAlign="center";
  ctx.fillText(fmt(w.size)+(w.confirmed?" ✓2EX":""),(x1+x2)/2,y-6);
  ctx.restore();
 });
 bubbles.concat(liqBubbles).forEach(b=>{
  let y=s.priceToCoordinate(b.price);
  if(y===null)return;
  let x=chart.timeScale().timeToCoordinate(b.time/1000+7200);
  if(x===null)x=cv.width-100;
  x=Math.min(x,cv.width-80);
  let r=Math.max(14,Math.min(30,10+Math.sqrt(b.amount)*3));
  ctx.save();ctx.globalAlpha=0.8;
  ctx.fillStyle=b.liq?"#9c27b0":b.whale?"#ff9800":
   (b.side==="BID"?"#089981":"#f23645");
  ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill();
  ctx.globalAlpha=1;ctx.fillStyle="#fff";
  ctx.font="bold 10px Arial";ctx.textAlign="center";
  ctx.fillText((b.liq?"LIQ ":b.whale?"WHALE ":"")+fmt(b.amount),x,y+3);
  ctx.restore();
 });
}
setInterval(draw,500);
chart.timeScale().subscribeVisibleTimeRangeChange(draw);
async function uc(){try{let c;
 if("SOURCEX"==="binance"){
  let d=await(await fetch(
   "https://data-api.binance.vision/api/v3/klines?symbol=CODEX&interval=TFX&limit=2")).json();
  let k=d[d.length-1];
  c={time:k[0]/1000+7200,open:+k[1],high:+k[2],low:+k[3],
     close:+k[4],vol:+k[5]};
 }else{
  let d=(await(await fetch(
   "https://www.okx.com/api/v5/market/candles?instId=CODEX&bar=TFX&limit=2")).json()).data[0];
  c={time:+d[0]/1000+7200,open:+d[1],high:+d[2],low:+d[3],
     close:+d[4],vol:+d[5]};
 }
 s.update(c);
 v.update({time:c.time,value:c.vol,
  color:c.close>=c.open?'#089981':'#f23645'});
 document.getElementById('ohlc').innerText=
  "C "+c.close+" Vol "+fmt(c.vol);
}catch(e){}}
async function ut(){try{let trades=[];
 if("SOURCEX"==="binance"){
  let d=await(await fetch(
   "https://data-api.binance.vision/api/v3/aggTrades?symbol=CODEX&limit=100")).json();
  d.forEach(t=>{if(t.a<=lastId)return;lastId=t.a;
   trades.push({price:+t.p,qty:+t.q,side:t.m?"SELL":"BUY"});});
 }else{
  let d=(await(await fetch(
   "https://www.okx.com/api/v5/market/trades?instId=CODEX&limit=100")).json()).data;
  d.reverse().forEach(t=>{let id=+t.tradeId;
   if(id<=lastId)return;lastId=id;
   trades.push({price:+t.px,qty:+t.sz,
    side:t.side.toUpperCase()});});
 }
 let buy=0,sell=0;
 let whaleQty={"BTCUSDT":2,"ETHUSDT":30,"PAXGUSDT":50,
  "US100-USDT-SWAP":500,"US30-USDT-SWAP":500}["CODEX"]||200;
 trades.forEach(t=>{
  if("LIQONX"==="1"&&t.qty>=whaleQty){
   liqBubbles.push({side:t.side==="BUY"?"ASK":"BID",
    price:t.price,amount:t.qty,time:Date.now(),whale:true});
   liqBubbles=liqBubbles.slice(-8);
   document.getElementById('liq').innerText=
    "WHALE "+t.side+" "+fmt(t.qty)+" @ "+t.price;
  }
  if(t.side==="BUY"){buy+=t.qty;cvdLive+=t.qty;}
  else{sell+=t.qty;cvdLive-=t.qty;}
  walls.forEach(w=>{
   if(w.status!=="ACTIVE")return;
   if(Math.abs(t.price-w.price)>BUCKETX*2)return;
   if(w.side==="BID"&&t.side==="SELL")w.absorbed+=t.qty;
   if(w.side==="ASK"&&t.side==="BUY")w.absorbed+=t.qty;
   if(w.absorbed>w.peak*0.2)bubble(w);
  });
 });
 if(trades.length)
  document.getElementById('tape').innerText=
   "Buy "+fmt(buy)+" Sell "+fmt(sell)+
   " CVDlive "+fmt(cvdLive);
 draw();
}catch(e){}}
async function ub(){try{let bids,asks;
 if("SOURCEX"==="binance"){
  let d=await(await fetch(
   "https://data-api.binance.vision/api/v3/depth?symbol=CODEX&limit=100")).json();
  bids=d.bids;asks=d.asks;
 }else{
  let d=(await(await fetch(
   "https://www.okx.com/api/v5/market/books?instId=CODEX&sz=100")).json()).data[0];
  bids=d.bids;asks=d.asks;
 }
 if(!bids.length||!asks.length)return;
 let B={},A={},bkt=BUCKETX;
 bids.forEach(x=>{let p=Math.floor(+x[0]/bkt)*bkt;
  B[p]=(B[p]||0)+(+x[1]);});
 asks.forEach(x=>{let p=Math.ceil(+x[0]/bkt)*bkt;
  A[p]=(A[p]||0)+(+x[1]);});
 let mid=(+bids[0][0]+ +asks[0][0])/2;
 check(B,A,mid);
 let maxB=Math.max(...Object.values(B),0);
 let maxA=Math.max(...Object.values(A),0);
 let wallB=+Object.keys(B).find(k=>B[k]===maxB);
 let wallA=+Object.keys(A).find(k=>A[k]===maxA);
 track("BID",wallB,maxB,median(Object.values(B)));
 track("ASK",wallA,maxA,median(Object.values(A)));
 draw();
 if("DISPLAYX"==="none")return;
 document.getElementById('wall').innerText=
  fmt(maxB)+" @ "+wallB+" | "+fmt(maxA)+" @ "+wallA;
 let rows='';
 for(let i=5;i>=-5;i--){
  let p=Math.round(mid/bkt)*bkt+i*bkt;
  let b=B[p]||0,a=A[p]||0;
  rows+='<tr><td class="'+(b===maxB&&b?'bigBid':'bid')+'">'+
   (b?fmt(b):'')+'</td><td>'+p.toLocaleString()+
   '</td><td class="'+(a===maxA&&a?'bigAsk':'ask')+'">'+
   (a?fmt(a):'')+'</td></tr>';
 }
 document.getElementById('rows').innerHTML=rows;
}catch(e){}}
let bybitWalls={bid:0,ask:0,bidSize:0,askSize:0};
async function ubybit(){
 if(!["BTCUSDT","ETHUSDT"].includes("CODEX"))return;
 try{
  let d=(await(await fetch(
   "https://api.bybit.com/v5/market/orderbook?category=linear&symbol=CODEX&limit=200")).json()).result;
  if(!d)return;
  let B={},A={};
  d.b.forEach(x=>{let p=Math.floor(+x[0]/BUCKETX)*BUCKETX;
   B[p]=(B[p]||0)+(+x[1]);});
  d.a.forEach(x=>{let p=Math.ceil(+x[0]/BUCKETX)*BUCKETX;
   A[p]=(A[p]||0)+(+x[1]);});
  bybitWalls.bidSize=Math.max(...Object.values(B),0);
  bybitWalls.askSize=Math.max(...Object.values(A),0);
  bybitWalls.bid=+Object.keys(B).find(k=>B[k]===bybitWalls.bidSize);
  bybitWalls.ask=+Object.keys(A).find(k=>A[k]===bybitWalls.askSize);
  walls.forEach(w=>{
   w.confirmed=false;
   if(w.side==="BID")
    w.confirmed=Math.abs(w.price-bybitWalls.bid)<=BUCKETX*3;
   if(w.side==="ASK")
    w.confirmed=Math.abs(w.price-bybitWalls.ask)<=BUCKETX*3;
  });
  draw();
 }catch(e){}
}
setInterval(ubybit,3000);
function liqStream(){
 if("LIQONX"!=="1")return;
 if("SOURCEX"!=="binance")return;
 if(!["BTCUSDT","ETHUSDT"].includes("CODEX"))return;
 let ws=new WebSocket("wss://fstream.binance.com/ws/"+
  "CODEX".toLowerCase()+"@forceOrder");
 ws.onmessage=function(e){
  let o=JSON.parse(e.data).o;
  if(!o)return;
  let qty=+o.q,price=+o.p||+o.ap;
  liqBubbles.push({side:o.S==="SELL"?"BID":"ASK",
   price:price,amount:qty,time:Date.now(),liq:true});
  liqBubbles=liqBubbles.slice(-8);
  document.getElementById('liq').innerText=
   "LIQ "+(o.S==="SELL"?"LONG":"SHORT")+" "+fmt(qty)+
   " @ "+price;
  draw();
 };
 ws.onclose=function(){setTimeout(liqStream,5000);};
}
setInterval(uc,2000);setInterval(ub,1000);
setInterval(ut,2000);uc();ub();ut();ubybit();liqStream();
</script>
"""
html=html.replace("DISPLAYX","block" if showBook else "none")
html=html.replace("WALLONX","1" if showWall else "0")
html=html.replace("LIQONX","1" if showLiq else "0")
html=html.replace("SYMBOLX",symbol)
html=html.replace("CANDLESX",json.dumps(candles))
html=html.replace("VOLUMESX",json.dumps(volumes))
html=html.replace("MARKERSX",json.dumps(markerList))
html=html.replace("LINESX",json.dumps(lines))
html=html.replace("VPVISIBLEX",json.dumps(vpVisible))
html=html.replace("VPFIXEDX",json.dumps(vpFixed))
html=html.replace("SOURCEX",source)
html=html.replace("CODEX",code)
html=html.replace("TFX",liveTf)
html=html.replace("BUCKETX",str(bucket))
components.html(html,height=580)
st.caption("Right bars: Visible VP green buy red sell yellow POC | Faint left bars: Fixed Today VP | Purple LIQ | Orange WHALE | ✓2EX wall")
if spxGex and showGex:
 strikes=sorted(set(spxGex["callBy"])|set(spxGex["putBy"]),
  reverse=True)
 rows=[]
 for k in strikes:
  if abs(k-spxGex["spot"])/spxGex["spot"]>0.03: continue
  rows.append([k,round(spxGex["callBy"].get(k,0)/1e6),
   round(spxGex["putBy"].get(k,0)/1e6),
   "★ TARGET" if k==spxGex["target"] else ""])
 st.subheader(f"{gexLabel} GEX Graph exp {spxGex['expiry']}")
 st.dataframe(pd.DataFrame(rows,
  columns=["Strike","Call GEX $M","Put GEX $M",""]),
  use_container_width=True)
st.subheader("Prediction M5 M15 H1")
rows=[]
for s in likely:
 side="BUY" if s["dir"]=="BULLISH" else "SELL"
 rows.append([side,s["tf"],str(s["tap"])+"%",
  str(s["prob"])+"%",f"{s['ratio']:.2f}x",
  "FVG" if s["fvg"] else "-",
  round(s["entry"],2),round(s["sl"],2),
  round(s["tp"],2),s["tpName"],"1:"+str(round(s["rr"],1)),
  "🔥" if any(t["signal"] is s for t in trades) else "WAIT"])
if rows:
 st.dataframe(pd.DataFrame(rows,columns=["Signal","TF",
  "Tap","Reversal","Ratio","FVG","Entry","SL","TP","TP Type","RR","Trade"]),
  use_container_width=True)
else:
 st.write("No likely OB yet")
st.subheader("OB Ratio")
rows=[]
for s in sorted(signals,key=lambda z:z["tap"],reverse=True)[:8]:
 rows.append(["★" if s["likely"] else "",s["tf"],s["dir"],
  s["time"].strftime("%H:%M"),round(s["obVol"],1),
  round(s["engVol"],1),f"{s['ratio']:.2f}x",
  str(s["tap"])+"%",str(s["prob"])+"%",s["touches"]])
if rows:
 st.dataframe(pd.DataFrame(rows,columns=["★","TF","Dir",
  "Time","OB Vol","Eng Vol","Ratio","Tap","Rev","Touch"]),
  use_container_width=True)