import streamlit as st
import requests, numpy as np, pandas as pd, json, io, re, statistics
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import streamlit.components.v1 as components

st.set_page_config(layout="wide")
st.markdown("<style>.block-container{padding:.5rem}</style>",unsafe_allow_html=True)
SYMBOLS={"BTCUSD":("binance","BTCUSDT"),"ETHUSD":("binance","ETHUSDT"),
"GOLD-XAU":("binance","XAUUSDT"),"GOLD-PAXG":("binance","PAXGUSDT"),
"US100":("okx","US100-USDT-SWAP"),"US30":("okx","US30-USDT-SWAP")}
TF={"M5":"5m","M15":"15m","H1":"1h"}; TFOKX={"M5":"5m","M15":"15m","H1":"1H"}
TFSEC={"M5":300,"M15":900,"H1":3600}
c1,c2,c3=st.columns([3,1,1])
symbol=c1.selectbox("Symbol",list(SYMBOLS)); tf=c2.selectbox("TF",["M5","M15","H1"])
refresh=c3.button("↻ Refresh")
with st.popover("Menu"):
 showBook=st.checkbox("Order Book",False); showWall=st.checkbox("Walls",True)
 showLiq=st.checkbox("Liquidation + Whale",True); onlyLikely=st.checkbox("Only likely OB",True)
 showGex=st.checkbox("GEX Graph",True); showVP=st.checkbox("VP Visible",True)
 showFixedVP=st.checkbox("VP Fixed Today",True)
source,code=SYMBOLS[symbol]; isGold="GOLD" in symbol
nowSA=datetime.now(ZoneInfo("Africa/Johannesburg"))
def money(x): return f"${x/1e9:+.2f}B" if abs(x)>=1e9 else f"${x/1e6:+.0f}M"

@st.cache_data(ttl=20,show_spinner=False)
def getData(source,code,t):
 fut=code in ["BTCUSDT","ETHUSDT","XAUUSDT"]
 if source=="binance":
  url="https://fapi.binance.com/fapi/v1/klines" if fut else "https://data-api.binance.vision/api/v3/klines"
  d=requests.get(url,params={"symbol":code,"interval":TF[t],"limit":1000},timeout=10).json()
  if not isinstance(d,list) or not d: raise ValueError("Binance no data "+str(d)[:100])
  df=pd.DataFrame(d,columns=["time","Open","High","Low","Close","Volume","ct","qv","tr","BuyVolume","bq","i"])
 else:
  rows=[]
  for ep in ["history-candles","candles"]:
   r=requests.get(f"https://www.okx.com/api/v5/market/{ep}",
    params={"instId":code,"bar":TFOKX[t],"limit":"300"},timeout=10).json()
   if r.get("data"): rows+=r["data"]
  if not rows: raise ValueError("OKX no data")
  df=pd.DataFrame(rows,columns=["time","Open","High","Low","Close","Volume","a","b","c"])
  df=df.drop_duplicates("time",keep="last")
  vol=df["Volume"].astype(float); rng=(df["High"].astype(float)-df["Low"].astype(float)).replace(0,1)
  df["BuyVolume"]=vol*((df["Close"].astype(float)-df["Low"].astype(float))/rng).clip(.05,.95)
 df["time"]=pd.to_datetime(df["time"].astype(float),unit="ms",utc=True)
 df=df.set_index("time").tz_convert("Africa/Johannesburg")
 for col in ["Open","High","Low","Close","Volume","BuyVolume"]: df[col]=df[col].astype(float)
 df["SellVolume"]=df["Volume"]-df["BuyVolume"]; df["Delta"]=df["BuyVolume"]-df["SellVolume"]
 return df[~df.index.duplicated(keep="last")].sort_index()

if refresh:
 getData.clear(); st.rerun()

def levelsOf(frame,label):
 if len(frame)<5: return []
 hist,edges=np.histogram(frame["Close"],bins=60,weights=frame["Volume"])
 centers=(edges[:-1]+edges[1:])/2; poc=int(np.argmax(hist)); lo=hi=poc; vol=hist[poc]
 while vol<hist.sum()*.7 and (lo>0 or hi<59):
  up=hist[hi+1] if hi<59 else -1; dn=hist[lo-1] if lo>0 else -1
  if up>=dn: hi+=1; vol+=hist[hi]
  else: lo-=1; vol+=hist[lo]
 return [{"type":label+" POC","price":float(centers[poc])},
  {"type":label+" VAH","price":float(centers[hi])},
  {"type":label+" VAL","price":float(centers[lo])}]

def profileOf(frame,bins=40):
 if len(frame)==0: return []
 lo,hi=float(frame["Low"].min()),float(frame["High"].max())
 if hi<=lo: return []
 step=(hi-lo)/bins; buy=np.zeros(bins); sell=np.zeros(bins)
 tp=((frame["High"]+frame["Low"]+frame["Close"])/3).values
 idx=np.clip(((tp-lo)/step).astype(int),0,bins-1)
 np.add.at(buy,idx,frame["BuyVolume"].values); np.add.at(sell,idx,frame["SellVolume"].values)
 total=buy+sell; poc=int(np.argmax(total))
 return [{"price":float(lo+step*(i+.5)),"buy":float(buy[i]),"sell":float(sell[i]),"poc":i==poc}
  for i in range(bins) if total[i]>0]

@st.cache_data(ttl=300,show_spinner=False)
def stooq(sym):
 try:
  r=requests.get("https://stooq.com/q/l/",params={"s":sym,"f":"sd2t2ohlcv","h":"","e":"csv"},timeout=8)
  row=pd.read_csv(io.StringIO(r.text)).iloc[0]; return float(row["Open"]),float(row["Close"])
 except Exception: return None,None

@st.cache_data(ttl=300,show_spinner=False)
def goldData():
 g={"dxy":None,"dxyChg":0,"xau":None,"yield10":None,"silverChg":0}
 o,c=stooq("^dxy")
 if c: g["dxy"]=c; g["dxyChg"]=(c-o)/o*100 if o else 0
 o,c=stooq("xauusd")
 if c: g["xau"]=c
 o,c=stooq("xagusd")
 if c and o: g["silverChg"]=(c-o)/o*100
 try:
  txt=requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv",params={"id":"DGS10"},timeout=8).text
  vals=pd.to_numeric(pd.read_csv(io.StringIO(txt)).iloc[:,1],errors="coerce").dropna()
  if len(vals): g["yield10"]=float(vals.iloc[-1])
 except Exception: pass
 return g

@st.cache_data(ttl=600,show_spinner=False)
def getGEX(ticker):
 try:
  d=requests.get("https://cdn.cboe.com/api/global/delayed_quotes/options/"+ticker+".json",
   timeout=15,headers={"User-Agent":"Mozilla/5.0"}).json()["data"]
  spot=float(d["current_price"]); today=datetime.now(ZoneInfo("America/New_York")).date(); parsed=[]
  for o in d["options"]:
   m=re.search(r"(\d{6})([CP])(\d{8})$",o["option"])
   if m: parsed.append((datetime.strptime(m.group(1),"%y%m%d").date(),m.group(2),int(m.group(3))/1000,o))
  if ticker=="_SPX": want=today
  else:
   oi={}
   for exp,typ,strike,o in parsed:
    if today<=exp<=today+timedelta(days=21): oi[exp]=oi.get(exp,0)+float(o.get("open_interest") or 0)
   if not oi: return None
   want=max(oi,key=lambda k:oi[k])
  if want<today: return None
  callBy={}; putBy={}; maxDist=.03 if ticker=="_SPX" else .04
  for exp,typ,strike,o in parsed:
   if exp!=want or abs(strike-spot)/spot>maxDist: continue
   gamma=float(o.get("gamma") or 0); oi=float(o.get("open_interest") or 0)
   if gamma<=0 or oi<=0: continue
   book=callBy if typ=="C" else putBy
   book[strike]=book.get(strike,0)+gamma*oi*100*spot*spot*.01
  if not callBy or not putBy: return None
  callTot,putTot=sum(callBy.values()),sum(putBy.values())
  dominant="PUT" if putTot>callTot else "CALL"
  ratio=max(callTot,putTot)/max(min(callTot,putTot),1)
  cands={k:v for k,v in (putBy if dominant=="PUT" else callBy).items()
   if (k<spot if dominant=="PUT" else k>spot)}
  return {"spot":spot,"callTot":callTot,"putTot":putTot,"balance":callTot-putTot,
   "dominant":dominant,"ratio":ratio,"target":max(cands,key=lambda k:cands[k]) if cands else None,
   "callBy":callBy,"putBy":putBy,"expiry":str(want)}
 except Exception: return None

@st.cache_data(ttl=60,show_spinner=False)
def getPos(source,code):
 pos={"oi":0,"funding":0,"longPct":50,"taker":1,"src":"neutral","oiUsd":0,
  "fundB":0,"fundOkx":0,"fundBybit":0,"crowd":0}
 try:
  if source=="binance" and code in ["BTCUSDT","ETHUSDT","XAUUSDT"]:
   b="https://fapi.binance.com"
   oi=requests.get(b+"/futures/data/openInterestHist",params={"symbol":code,"period":"5m","limit":13},timeout=8).json()
   if isinstance(oi,list) and len(oi)>=2:
    old=float(oi[0]["sumOpenInterestValue"]); pos["oiUsd"]=float(oi[-1]["sumOpenInterestValue"])
    pos["oi"]=(pos["oiUsd"]-old)/old*100 if old else 0
   fr=requests.get(b+"/fapi/v1/premiumIndex",params={"symbol":code},timeout=8).json()
   pos["fundB"]=float(fr["lastFundingRate"])*100; pos["funding"]=pos["fundB"]
   ls=requests.get(b+"/futures/data/globalLongShortAccountRatio",params={"symbol":code,"period":"5m","limit":1},timeout=8).json()
   if ls: pos["longPct"]=float(ls[-1]["longAccount"])*100
   tk=requests.get(b+"/futures/data/takerlongshortRatio",params={"symbol":code,"period":"5m","limit":1},timeout=8).json()
   if tk: pos["taker"]=float(tk[-1]["buySellRatio"])
   pos["src"]="Binance Futures"
   if code=="XAUUSDT":
    ok=requests.get("https://www.okx.com/api/v5/public/funding-rate",params={"instId":"XAU-USDT-SWAP"},timeout=8).json()
    if ok.get("data"): pos["fundOkx"]=float(ok["data"][0]["fundingRate"])*100
    by=requests.get("https://api.bybit.com/v5/market/tickers",params={"category":"linear","symbol":"XAUUSDT"},timeout=8).json()
    if by.get("result",{}).get("list"): pos["fundBybit"]=float(by["result"]["list"][0]["fundingRate"])*100
    funds=[x for x in [pos["fundB"],pos["fundOkx"],pos["fundBybit"]] if x!=0]
    pos["funding"]=statistics.median(funds) if funds else pos["fundB"]
    pos["src"]="Binance+OKX+Bybit XAU median funding"
  elif source=="okx":
   fr=requests.get("https://www.okx.com/api/v5/public/funding-rate",params={"instId":code},timeout=8).json()
   if fr.get("data"): pos["funding"]=float(fr["data"][0]["fundingRate"])*100
   ls=requests.get("https://www.okx.com/api/v5/rubik/stat/contracts/long-short-account-ratio",
    params={"ccy":code.split("-")[0],"period":"5m"},timeout=8).json()
   if ls.get("data"):
    r=float(ls["data"][0][1]); pos["longPct"]=r/(1+r)*100
   pos["src"]="OKX"
 except Exception: pass
 crowd=max(-25,min(25,pos["funding"]*700))+max(-25,min(25,(pos["longPct"]-50)*1.7))\
  +max(-10,min(10,(pos["taker"]-1)*35))+max(-10,min(10,pos["oi"]*4*(1 if pos["longPct"]>=50 else -1)))
 pos["crowd"]=int(max(-85,min(85,round(crowd)))); return pos

try: data={t:getData(source,code,t).copy() for t in TF}
except Exception as e: st.error("Data error: "+str(e)); st.stop()
df,d15=data[tf],data["M15"]; price=float(df["Close"].iloc[-1])
today=df.index[-1].date(); days=sorted(set(d15.index.date))
prev=days[-2] if len(days)>=2 else None
marketClosed=(nowSA.date()-today).days>=1 and symbol in ["US100","US30"]
levels=levelsOf(d15[d15.index.date>=(prev or today)],"M15")
if prev:
 yday,tod=d15[d15.index.date==prev],d15[d15.index.date==today]
 for l in levelsOf(yday,"PrevDay"):
  if not bool(((tod["Low"]<=l["price"])&(tod["High"]>=l["price"])).any()):
   l["type"]+=" NAKED"; levels.append(l)
valid=[l for l in levels if abs(price-l["price"])/price<.03]
poc=[l for l in levels if l["type"]=="M15 POC"]
bias="BULLISH" if poc and price>poc[0]["price"] else "BEARISH" if poc else "NEUTRAL"
near=lambda p:any(abs(p-l["price"])/price<.002 for l in valid)
tod15=d15[d15.index.date==today].copy()
if len(tod15)<10 and prev: tod15=d15[d15.index.date==prev].copy()
tod15["CVD"]=tod15["Delta"].cumsum(); cvd=float(tod15["CVD"].iloc[-1]) if len(tod15) else 0
cvdDiv="NONE"
if len(tod15)>=20:
 r,b=tod15.tail(10),tod15.iloc[-20:-10]
 if r["High"].max()>b["High"].max() and r["CVD"].max()<b["CVD"].max(): cvdDiv="BEARISH"
 if r["Low"].min()<b["Low"].min() and r["CVD"].min()>b["CVD"].min(): cvdDiv="BULLISH"
pos=getPos(source,code); gold=goldData() if isGold else None
if gold: gold=dict(gold); gold["premium"]=price-gold["xau"] if gold["xau"] else 0
gexLabel="SPX" if symbol in ["US100","US30"] else "GLD" if isGold else None
gex=getGEX("_SPX" if gexLabel=="SPX" else "GLD") if gexLabel else None
gexBias="NONE"; gexTarget=None
if gex:
 if gex["ratio"]>=1.8 and max(gex["callTot"],gex["putTot"])>50e6:
  gexBias="BEARISH" if gex["dominant"]=="PUT" else "BULLISH"
 if gex["target"]: gexTarget=price*gex["target"]/gex["spot"]
session="MARKET CLOSED" if marketClosed else "London" if 9<=nowSA.hour<12 else "NY/COMEX" if 15<=nowSA.hour<18 else "Asian chop"
st.markdown(f"## {symbol} {price:,.2f} {bias}")
st.caption(f"Calculated {nowSA.strftime('%H:%M:%S')} SAST | OI {pos['oi']:+.2f}% Funding {pos['funding']:+.4f}% "
 f"Long {pos['longPct']:.0f}% Taker {pos['taker']:.2f} Crowd {pos['crowd']:+d} CVD {cvd:,.0f} {cvdDiv} | {session}")
if gold:
 st.caption(f"GOLD DXY {gold['dxy']} ({gold['dxyChg']:+.2f}%) US10Y {gold['yield10']}% XAU {gold['xau']} "
  f"Basis/Premium {gold['premium']:+.2f} Silver {gold['silverChg']:+.2f}%")
 st.caption(f"XAU POS {pos['src']} OI ${pos['oiUsd']/1e6:.0f}M Funding B {pos['fundB']:+.4f}% "
  f"OKX {pos['fundOkx']:+.4f}% Bybit {pos['fundBybit']:+.4f}%")
if gexLabel:
 if gex:
  base=f"{gexLabel} GEX exp {gex['expiry']} Bal {money(gex['balance'])} Calls {money(gex['callTot'])} Puts {money(gex['putTot'])} {gex['dominant']} {gex['ratio']:.1f}:1 Bias {gexBias}"
  st.caption(base+(f" Target {gexTarget:,.0f}" if gexTarget else " Target None"))
 else: st.caption(f"{gexLabel} GEX no data")

def scan(frame,label,want):
 out=[]; view=frame.copy()
 if len(view)>2 and view.index[-1].date()==nowSA.date(): view=view.iloc[:-1]
 view["Body"]=(view["Close"]-view["Open"]).abs()
 avg=view["Body"].rolling(20).mean().fillna(view["Body"].mean())
 avgVol=view["Volume"].rolling(20).mean().fillna(view["Volume"].mean())
 for i in range(1,len(view)):
  if view.index[i].date()!=want: continue
  p,c=view.iloc[i-1],view.iloc[i]
  ratio=float(c["Volume"]/p["Volume"]) if p["Volume"] else 0
  bull=p["Close"]<p["Open"] and c["Close"]>c["Open"] and c["Body"]>avg.iloc[i]*1.5 and c["Close"]>p["High"]
  bear=p["Close"]>p["Open"] and c["Close"]<c["Open"] and c["Body"]>avg.iloc[i]*1.5 and c["Close"]<p["Low"]
  if not (bull or bear) or ratio<=1 or c["Volume"]<=avgVol.iloc[i]: continue
  after=view.iloc[i+2:]
  touches=int(((after["Low"]<=p["High"])&(after["High"]>=p["Low"])).sum()) if len(after) else 0
  score=sum([ratio>=1.3,near((p["High"]+p["Low"])/2),c["Body"]>avg.iloc[i]*2,touches<=1])
  if score<2: continue
  fvg=False
  if i+1<len(view):
   n=view.iloc[i+1]
   fvg=bool(n["Low"]>p["High"] and c["Low"]>p["High"]) if bull else bool(n["High"]<p["Low"] and c["High"]<p["Low"])
  out.append({"tf":label,"day":"Today" if want==today else "PrevDay","dir":"BULLISH" if bull else "BEARISH",
   "time":view.index[i-1],"high":float(p["High"]),"low":float(p["Low"]),"ratio":ratio,
   "touches":touches,"score":score,"fvg":fvg,"obVol":float(p["Volume"]),"engVol":float(c["Volume"]),"likely":False})
 return out

signals=[]
for t in TF: signals+=scan(data[t],t,today)
if prev:
 for t in ["M15","H1"]: signals+=scan(data[t],t,prev)
tfRank={"M5":1,"M15":2,"H1":3}; dedup=[]
for s in sorted(signals,key=lambda z:tfRank[z["tf"]],reverse=True):
 mid=(s["high"]+s["low"])/2
 if any(d["dir"]==s["dir"] and d["day"]==s["day"] and abs((d["high"]+d["low"])/2-mid)/price<.001 for d in dedup): continue
 dedup.append(s)
signals=dedup
for s in signals:
 mid=(s["high"]+s["low"])/2; dist=abs(price-mid)/price*100
 ageH=(nowSA-s["time"].to_pydatetime()).total_seconds()/3600; s["ageH"]=ageH
 tap=20+{"M5":10,"M15":18,"H1":25}[s["tf"]]+s["score"]*5
 tap+=15 if s["ratio"]>=2 else 10 if s["ratio"]>=1.3 else 4
 tap+=20 if s["touches"]==0 else 8 if s["touches"]==1 else -10
 tap+=15 if near(mid) else 0; tap+=8 if s["fvg"] else 0; tap+=5 if s["day"]=="PrevDay" else 0
 tap+=10 if .2<=dist<.8 else 5 if dist<.2 else -15 if dist>2 else 0
 tap+=5 if bias==s["dir"] else 0
 tap-=10 if s["day"]=="Today" and ageH>6 else 0
 if s["dir"]=="BULLISH" and mid>price: tap-=25
 if s["dir"]=="BEARISH" and mid<price: tap-=25
 s["tap"]=int(max(5,min(95,tap)))
 prob=35+(25 if s["ratio"]>=2 else 18 if s["ratio"]>=1.3 else 8)
 prob+=15 if s["touches"]==0 else 5 if s["touches"]==1 else -10
 prob+=10 if near(mid) else 0; prob+=8 if s["fvg"] else 0
 prob+=5 if 9<=nowSA.hour<12 or 15<=nowSA.hour<18 else 0
 bear=s["dir"]=="BEARISH"; sign=1 if bear else -1
 if sign*pos["funding"]>.03: prob+=8
 if sign*pos["funding"]<-.03: prob-=8
 if bear and pos["longPct"]>65: prob+=7
 if not bear and pos["longPct"]<35: prob+=7
 if bear and pos["taker"]<.9: prob+=5
 if not bear and pos["taker"]>1.1: prob+=5
 if cvdDiv==s["dir"]: prob+=10
 if gold:
  if sign*gold["dxyChg"]>.2: prob+=8
  if sign*gold["dxyChg"]<-.2: prob-=8
  if sign*gold["silverChg"]<-.5: prob+=4
 if gexBias==s["dir"]: prob+=12
 if gexBias not in ["NONE",s["dir"]]: prob-=12
 prob+=int(sign*pos["crowd"]*.12); prob+=3 if abs(pos["oi"])>1 else 0
 s["prob"]=int(max(5,min(95,prob)))

likely=[]
for group in [[s for s in signals if s["dir"]=="BULLISH" and (s["high"]+s["low"])/2<price],
              [s for s in signals if s["dir"]=="BEARISH" and (s["high"]+s["low"])/2>price]]:
 if group:
  best=max(group,key=lambda z:z["tap"]); best["likely"]=True; likely.append(best)
if len(likely)==2:
 a,b=likely
 if not (a["high"]<b["low"] or b["high"]<a["low"]):
  keep=max(likely,key=lambda z:z["tap"])
  for s in likely:
   if s is not keep: s["likely"]=False
  likely=[keep]
trades=[]
for s in likely:
 entry=(s["high"]+s["low"])/2
 if s["dir"]=="BULLISH":
  sl,side=s["low"],"BUY"; tg=[l for l in valid if l["price"]>entry+abs(entry-sl)]
  target=min(tg,key=lambda z:z["price"]) if tg else None
  tp=target["price"] if target else entry+2*abs(entry-sl); tpName=target["type"] if target else "2R"
  if gexTarget and gexBias=="BULLISH" and entry<gexTarget<entry*1.02 and (gexTarget-entry)/(abs(entry-sl) or 1)>=1.2:
   tp,tpName=gexTarget,"GEX TARGET"
  if tp<=entry: tp,tpName=entry+2*abs(entry-sl),"2R"
  s["status"]="MISSED" if price<sl else "TAPPED" if price<=entry else "INSIDE ZONE" if price<=s["high"] else "WAIT"
 else:
  sl,side=s["high"],"SELL"; tg=[l for l in valid if l["price"]<entry-abs(sl-entry)]
  target=max(tg,key=lambda z:z["price"]) if tg else None
  tp=target["price"] if target else entry-2*abs(sl-entry); tpName=target["type"] if target else "2R"
  if gexTarget and gexBias=="BEARISH" and entry*.98<gexTarget<entry and (entry-gexTarget)/(abs(sl-entry) or 1)>=1.2:
   tp,tpName=gexTarget,"GEX TARGET"
  if tp>=entry: tp,tpName=entry-2*abs(sl-entry),"2R"
  s["status"]="MISSED" if price>sl else "TAPPED" if price>=entry else "INSIDE ZONE" if price>=s["low"] else "WAIT"
 rr=abs(tp-entry)/(abs(entry-sl) or 1)
 s.update({"entry":entry,"sl":sl,"tp":tp,"rr":rr,"tpName":tpName})
 if not marketClosed and s["status"]!="MISSED" and s["tap"]>=75 and s["prob"]>=70 and s["ratio"]>=1.3 and s["touches"]<=1 and rr>=1.2:
  trades.append({"side":side,"tf":s["tf"],"entry":entry,"sl":sl,"tp":tp,"rr":rr,"prob":s["prob"],"signal":s})
for tr in trades:
 st.success(f"🔥 {tr['side']} {tr['tf']} {tr['signal']['status']} Entry {tr['entry']:,.2f} SL {tr['sl']:,.2f} "
  f"TP {tr['tp']:,.2f} {tr['signal']['tpName']} RR 1:{tr['rr']:.1f} Prob {tr['prob']}%")
if likely and not trades:
 for s in likely: st.warning(f"★ {s['dir']} OB {s['tf']} {s['status']} Tap {s['tap']}% Rev {s['prob']}% {s['ratio']:.2f}x Age {s['ageH']:.1f}h")

view=df.tail(160); vpV=profileOf(view) if showVP else []
fixed=df[df.index.date==today]; fixedDate=today
if len(fixed)<10 and prev: fixed=df[df.index.date==prev]; fixedDate=prev
vpF=profileOf(fixed) if showFixedVP else []
candles=[]; volumes=[]
for t,r in view.iterrows():
 ts=int(t.timestamp())+7200
 candles.append({"time":ts,"open":float(r["Open"]),"high":float(r["High"]),"low":float(r["Low"]),"close":float(r["Close"])})
 volumes.append({"time":ts,"value":float(r["Volume"]),"color":"#089981" if r["Close"]>=r["Open"] else "#f23645"})
raw=[{"price":l["price"],"color":"#f23645" if "POC" in l["type"] else "#2962ff","title":l["type"]} for l in valid]
if gexTarget and abs(gexTarget-price)/price<.03:
 raw.append({"price":gexTarget,"color":"#e040fb","title":f"GEX TARGET {gexBias}"})
draw=[s for s in signals if s["day"]=="Today" and s["tf"]==tf]
if onlyLikely: draw=[s for s in draw if s["likely"]]
for s in likely:
 if s not in draw: draw.append(s)
for s in draw:
 col="#089981" if s["dir"]=="BULLISH" else "#f23645"
 raw.append({"price":s["high"],"color":col,"title":f"{'★ TAP '+str(s['tap'])+'% ' if s['likely'] else ''}{s['dir']} OB {s['ratio']:.2f}x"})
 raw.append({"price":s["low"],"color":col,"title":"OB bottom"})
for tr in trades:
 raw+=[{"price":tr["entry"],"color":"#fff","title":f"{tr['side']} ENTRY {tr['prob']}%"},
  {"price":tr["sl"],"color":"#f23645","title":"SL"},
  {"price":tr["tp"],"color":"#089981","title":f"TP {tr['signal']['tpName']} RR1:{tr['rr']:.1f}"}]
lines=[]
for l in raw:
 found=[e for e in lines if abs(e["price"]-l["price"])/price<.0002]
 if found:
  if l["title"] not in found[0]["title"]: found[0]["title"]+=" | "+l["title"]
 else: lines.append(dict(l))
vStart,vEnd=int(view.index[0].timestamp())+7200,int(view.index[-1].timestamp())+7200
markers={}
for s in draw:
 ts=int(s["time"].timestamp())+7200
 if vStart<=ts<=vEnd:
  if ts in markers: markers[ts]["text"]+="+OB"
  else: markers[ts]={"time":ts,"position":"aboveBar","color":"#089981" if s["dir"]=="BULLISH" else "#f23645",
   "shape":"arrowDown","text":"★OB" if s["likely"] else "OB"}
markerList=[markers[k] for k in sorted(markers)]
bucket=1 if isGold else 5 if symbol in ["US100","US30"] else 10
liveTf=TF[tf] if source=="binance" else TFOKX[tf]

html=r"""
<style>body{margin:0;background:#131722;color:#d1d4dc;font-family:Arial;font-size:12px}
#top{display:flex;gap:10px;flex-wrap:wrap;background:#1e222d;padding:6px}
#box{position:relative;height:520px}#chart{height:520px}
#cv{position:absolute;left:0;top:0;pointer-events:none;z-index:5}
#book{display:__DISPLAY__}table{width:100%;text-align:center}.bid{color:#089981}.ask{color:#f23645}</style>
<div id="top"><b>__SYMBOL__ __TF__ LIVE 1s</b><span id="ohlc"></span><span id="tape"></span><span id="liq"></span></div>
<div id="box"><div id="chart"></div><canvas id="cv"></canvas></div>
<div id="book"><div id="wall" style="text-align:center"></div>
<table><tr><th>BID</th><th>PRICE</th><th>ASK</th></tr><tbody id="rows"></tbody></table></div>
<script src="https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js"></script>
<script>
const el=id=>document.getElementById(id),box=el('box');
const chart=LightweightCharts.createChart(el('chart'),
{layout:{background:{color:'#131722'},textColor:'#d1d4dc'},
grid:{vertLines:{color:'#1e222d'},horzLines:{color:'#1e222d'}},timeScale:{timeVisible:true}});
const s=chart.addCandlestickSeries({upColor:'#089981',downColor:'#f23645',borderVisible:false,
wickUpColor:'#089981',wickDownColor:'#f23645'});
const v=chart.addHistogramSeries({priceScaleId:''});
chart.priceScale('').applyOptions({scaleMargins:{top:.86,bottom:0}});
s.setData(__CANDLES__);v.setData(__VOLUMES__);s.setMarkers(__MARKERS__);
__LINES__.forEach(l=>s.createPriceLine({price:l.price,color:l.color,lineWidth:1,lineStyle:2,title:l.title}));
chart.timeScale().fitContent();
let walls=[],bubbles=[],cand={},lastId=0,first=true,cvd=0,live=null,lastP=0,disp=0,sockets=[],timers=[],busy={},dead=false;
const vpV=__VPV__,vpF=__VPF__,TFSEC=__TFSEC__,BKT=__BUCKET__;
const ISFUT=["BTCUSDT","ETHUSDT","XAUUSDT"].includes("__CODE__");
const BASE=ISFUT?"https://fapi.binance.com/fapi/v1":"https://data-api.binance.vision/api/v3";
const fmt=n=>n>=100?n.toFixed(0):n.toFixed(1);
window.addEventListener('pagehide',()=>{dead=true;sockets.forEach(ws=>{try{ws.close()}catch(e){}});timers.forEach(clearInterval)});
window.addEventListener('resize',()=>{if(chart.resize)chart.resize(box.clientWidth,520);draw()});
function every(fn,ms){timers.push(setInterval(fn,ms))}
function med(a){let b=[...a].sort((x,y)=>x-y);b.pop();return b[Math.floor(b.length/2)]||0}
function track(side,price,size,m){
 if("__WALL__"!=="1"||!price||size<m*4)return;
 let now=Date.now(),act=walls.find(w=>w.side===side&&w.status==="ACTIVE");
 if(act&&Math.abs(price-act.price)<=BKT*3){act.price=price;act.size=size;act.peak=Math.max(act.peak,size);return}
 let k=side+Math.round(price/BKT);
 if(!cand[k])cand[k]={n:0,first:now,last:now};cand[k].n++;cand[k].last=now;
 if(cand[k].n<3)return;
 walls=walls.filter(w=>!(w.side===side&&w.status==="ACTIVE"));
 walls.push({side,price,size,peak:size,absorbed:0,start:cand[k].first,end:null,remove:null,status:"ACTIVE",confirmed:false});
}
function bubble(w){
 let now=Date.now(),old=bubbles.find(b=>b.side===w.side&&Math.abs(b.price-w.price)<=BKT*2&&now-b.time<60000);
 let amt="__SOURCE__"==="okx"?w.absorbed:w.absorbed*w.price;
 if(old){old.usd=amt;old.time=now;return}
 bubbles.push({side:w.side,price:w.price,usd:amt,time:now});bubbles=bubbles.slice(-8);
}
function check(B,A,mid){
 let now=Date.now();
 walls.forEach(w=>{
  if(w.status!=="ACTIVE"||now-w.start<5000)return;
  let book=w.side==="BID"?B:A,ns=0;
  Object.keys(book).forEach(k=>{if(Math.abs(+k-w.price)<=BKT*2)ns=Math.max(ns,book[k])});
  if(Math.abs(mid-w.price)<=BKT){if(w.absorbed>w.peak*.2)bubble(w);w.status="TESTED";w.end=now;w.remove=now+300000}
  else if(ns<w.peak*.3){w.status="SPOOF";w.end=now;w.remove=now+300000}
  else w.size=ns;
 });
 walls=walls.filter(w=>!w.remove||now<w.remove);
}
function draw(){
 let now=Date.now();bubbles=bubbles.filter(b=>now-b.time<300000);
 Object.keys(cand).forEach(k=>{if(now-cand[k].last>10000)delete cand[k]});
 const cv=el('cv');cv.width=box.clientWidth;cv.height=520;
 const x=cv.getContext('2d');x.clearRect(0,0,cv.width,520);
 function prof(p,off,maxW,alpha){
  if(!p.length)return;let mv=Math.max(...p.map(z=>z.buy+z.sell),1);
  p.forEach(z=>{let y=s.priceToCoordinate(z.price);if(y===null)return;
   let tot=z.buy+z.sell,w=tot/mv*maxW,bw=tot?z.buy/tot*w:0,xx=cv.width-70-off;
   x.save();x.globalAlpha=alpha;x.fillStyle=z.poc?"#ffeb3b":"#089981";x.fillRect(xx-bw,y-2,bw,4);
   x.fillStyle=z.poc?"#ff9800":"#f23645";x.fillRect(xx-w,y-2,w-bw,4);
   if(z.poc){x.globalAlpha=1;x.fillStyle="#ffeb3b";x.font="bold 10px Arial";x.textAlign="right";
    x.fillText("VP POC",Math.max(45,xx-w-4),y+3)}
   x.restore();});
 }
 prof(vpV,0,110,.55);prof(vpF,115,55,.35);
 let seen={};
 walls.forEach(w=>{
  if(w.status==="ACTIVE"&&seen[w.side])return;if(w.status==="ACTIVE")seen[w.side]=1;
  let y=s.priceToCoordinate(w.price);if(y===null)return;
  let x2=chart.timeScale().timeToCoordinate((w.end||now)/1000+7200);
  if(x2===null)x2=cv.width-70;x2=Math.max(0,Math.min(x2,cv.width-70));
  let x1=chart.timeScale().timeToCoordinate(w.start/1000+7200);
  if(x1===null||x2-x1<120)x1=x2-140;x1=Math.max(0,x1);
  let col=w.side==="BID"?"#089981":"#f23645";
  x.save();x.globalAlpha=w.status==="ACTIVE"?.95:.4;x.strokeStyle=col;x.lineWidth=4;x.lineCap="round";
  if(w.status==="SPOOF")x.setLineDash([8,6]);
  x.beginPath();x.moveTo(x1,y);x.lineTo(x2,y);x.stroke();x.setLineDash([]);
  x.fillStyle=col;x.font="bold 11px Arial";x.textAlign="center";
  x.fillText(fmt(w.size)+(w.confirmed?" ✓2EX":""),(x1+x2)/2,y-6);x.restore();
 });
 bubbles.forEach(b=>{
  let y=s.priceToCoordinate(b.price);if(y===null)return;
  let xx=chart.timeScale().timeToCoordinate(b.time/1000+7200);
  if(xx===null)xx=cv.width-100;xx=Math.max(40,Math.min(xx,cv.width-80));
  let r=Math.max(14,Math.min(30,10+Math.sqrt(b.usd/10000)));
  x.save();x.globalAlpha=.8;x.fillStyle=b.liq?"#9c27b0":b.whale?"#ff9800":b.side==="BID"?"#089981":"#f23645";
  x.beginPath();x.arc(xx,y,r,0,Math.PI*2);x.fill();x.globalAlpha=1;x.fillStyle="#fff";
  x.font="bold 10px Arial";x.textAlign="center";
  let label="__SOURCE__"==="okx"?fmt(b.usd)+"ct":"$"+fmt(b.usd/1000)+"k";
  x.fillText((b.liq?"LIQ ":b.whale?"WHALE ":"")+label,xx,y+3);x.restore();
 });
}
every(draw,500);chart.timeScale().subscribeVisibleTimeRangeChange(draw);
async function uc(){if(busy.uc)return;busy.uc=1;try{let c;
 if("__SOURCE__"==="binance"){
  let d=await(await fetch(BASE+"/klines?symbol=__CODE__&interval=__TF__&limit=2")).json(),k=d[d.length-1];
  c={time:k[0]/1000+7200,open:+k[1],high:+k[2],low:+k[3],close:+k[4],vol:+k[5]};
 }else{
  let d=(await(await fetch("https://www.okx.com/api/v5/market/candles?instId=__CODE__&bar=__TF__&limit=2")).json()).data[0];
  c={time:+d[0]/1000+7200,open:+d[1],high:+d[2],low:+d[3],close:+d[4],vol:+d[5]};
 }
 if(!live||c.time>=live.time)live=c;lastP=c.close;
 if(!disp||Math.abs(disp-lastP)/lastP>.003)disp=lastP;
 s.update(c);v.update({time:c.time,value:c.vol,color:c.close>=c.open?'#089981':'#f23645'});
}catch(e){}finally{busy.uc=0}}
function smooth(){
 if(!live)return;
 disp=Math.abs(disp-lastP)/lastP>.003?lastP:disp+(lastP-disp)*.35;
 s.update({time:live.time,open:live.open,high:Math.max(live.high,disp),low:Math.min(live.low,disp),close:disp});
 v.update({time:live.time,value:live.vol,color:disp>=live.open?'#089981':'#f23645'});
 el('ohlc').innerText="C "+disp.toFixed(2)+" Vol "+fmt(live.vol);
}
let wsDelay=2000;
function liveWS(){
 if(dead||"__SOURCE__"!=="binance"||!ISFUT)return;
 let ws=new WebSocket("wss://fstream.binance.com/ws/__CODE_LOWER__@aggTrade");sockets.push(ws);
 ws.onopen=()=>wsDelay=2000;
 ws.onmessage=e=>{let d=JSON.parse(e.data);lastP=+d.p;
  let ct=Math.floor(d.T/1000/TFSEC)*TFSEC+7200;
  if(!live||ct>live.time)live={time:ct,open:lastP,high:lastP,low:lastP,close:lastP,vol:+d.q};
  else{live.close=lastP;live.vol+=+d.q;live.high=Math.max(live.high,lastP);live.low=Math.min(live.low,lastP)}};
 ws.onclose=()=>{if(!dead){setTimeout(liveWS,wsDelay);wsDelay=Math.min(20000,wsDelay*2)}};
}
async function ut(){if(busy.ut)return;busy.ut=1;try{let trades=[];
 if("__SOURCE__"==="binance"){
  let d=await(await fetch(BASE+"/aggTrades?symbol=__CODE__&limit=100")).json();
  if(Array.isArray(d))d.forEach(t=>{if(t.a<=lastId)return;lastId=t.a;if(!first)trades.push({price:+t.p,qty:+t.q,side:t.m?"SELL":"BUY"})});
 }else{
  let d=(await(await fetch("https://www.okx.com/api/v5/market/trades?instId=__CODE__&limit=100")).json()).data;
  if(d)d.reverse().forEach(t=>{let id=+t.tradeId;if(id<=lastId)return;lastId=id;
   if(!first)trades.push({price:+t.px,qty:+t.sz,side:((t.side||"buy")+"").toUpperCase()})});
 }
 first=false;let buy=0,sell=0;
 trades.forEach(t=>{
  let whale="__SOURCE__"==="okx"?t.qty>=2000:t.qty*t.price>500000;
  if("__LIQ__"==="1"&&whale){
   bubbles.push({side:t.side==="BUY"?"ASK":"BID",price:t.price,usd:"__SOURCE__"==="okx"?t.qty:t.qty*t.price,time:Date.now(),whale:true});
   bubbles=bubbles.slice(-8);el('liq').innerText="WHALE "+t.side+" "+fmt(t.qty)+" @ "+t.price;}
  if(t.side==="BUY"){buy+=t.qty;cvd+=t.qty}else{sell+=t.qty;cvd-=t.qty}
  walls.forEach(w=>{if(w.status!=="ACTIVE"||Math.abs(t.price-w.price)>BKT*2)return;
   if(w.side==="BID"&&t.side==="SELL")w.absorbed+=t.qty;
   if(w.side==="ASK"&&t.side==="BUY")w.absorbed+=t.qty;
   if(w.absorbed>w.peak*.2)bubble(w);});
 });
 if(trades.length)el('tape').innerText="Buy "+fmt(buy)+" Sell "+fmt(sell)+" CVDlive "+fmt(cvd)+("__SOURCE__"==="okx"?" ct":"");
 draw();
}catch(e){}finally{busy.ut=0}}
async function ub(){if(busy.ub)return;busy.ub=1;try{let bids,asks;
 if("__SOURCE__"==="binance"){
  let d=await(await fetch(BASE+"/depth?symbol=__CODE__&limit=100")).json();bids=d.bids;asks=d.asks;
 }else{
  let d=(await(await fetch("https://www.okx.com/api/v5/market/books?instId=__CODE__&sz=100")).json()).data[0];
  bids=d.bids;asks=d.asks;
 }
 if(bids&&asks&&bids.length&&asks.length){
  let B={},A={};
  bids.forEach(z=>{let p=Math.floor(+z[0]/BKT)*BKT;B[p]=(B[p]||0)+ +z[1]});
  asks.forEach(z=>{let p=Math.ceil(+z[0]/BKT)*BKT;A[p]=(A[p]||0)+ +z[1]});
  let mid=(+bids[0][0]+ +asks[0][0])/2;check(B,A,mid);
  let maxB=Math.max(...Object.values(B)),maxA=Math.max(...Object.values(A));
  let wB=+Object.keys(B).find(k=>B[k]===maxB),wA=+Object.keys(A).find(k=>A[k]===maxA);
  track("BID",wB,maxB,med(Object.values(B)));track("ASK",wA,maxA,med(Object.values(A)));draw();
  if("__DISPLAY__"!=="none"){
   el('wall').innerText=fmt(maxB)+" @ "+wB+" | "+fmt(maxA)+" @ "+wA;
   let rows="";
   for(let i=5;i>=-5;i--){let p=Math.round(mid/BKT)*BKT+i*BKT;
    rows+="<tr><td class='bid'>"+(B[p]?fmt(B[p]):"")+"</td><td>"+p.toLocaleString()+"</td><td class='ask'>"+(A[p]?fmt(A[p]):"")+"</td></tr>"}
   el('rows').innerHTML=rows;
  }
 }
}catch(e){}finally{busy.ub=0}}
async function uby(){
 if(!ISFUT||busy.uby)return;busy.uby=1;
 walls.forEach(w=>w.confirmed=false);
 try{
  let d=(await(await fetch("https://api.bybit.com/v5/market/orderbook?category=linear&symbol=__CODE__&limit=200")).json()).result;
  if(d){let B={},A={};
   d.b.forEach(z=>{let p=Math.floor(+z[0]/BKT)*BKT;B[p]=(B[p]||0)+ +z[1]});
   d.a.forEach(z=>{let p=Math.ceil(+z[0]/BKT)*BKT;A[p]=(A[p]||0)+ +z[1]});
   let bW=+Object.keys(B).reduce((a,k)=>B[k]>B[a]?k:a),aW=+Object.keys(A).reduce((a,k)=>A[k]>A[a]?k:a);
   walls.forEach(w=>{let tol=Math.max(BKT*3,w.price*.0005);
    w.confirmed=Math.abs(w.price-(w.side==="BID"?bW:aW))<=tol});
   draw();
  }
 }catch(e){}finally{busy.uby=0}
}
let liqDelay=2000;
function liqWS(){
 if(dead||"__LIQ__"!=="1"||"__SOURCE__"!=="binance"||!ISFUT)return;
 let ws=new WebSocket("wss://fstream.binance.com/ws/__CODE_LOWER__@forceOrder");sockets.push(ws);
 ws.onopen=()=>liqDelay=2000;
 ws.onmessage=e=>{let o=JSON.parse(e.data).o;if(!o)return;
  let qty=+o.q,price=+o.p||+o.ap;
  bubbles.push({side:o.S==="SELL"?"BID":"ASK",price,usd:qty*price,time:Date.now(),liq:true});
  bubbles=bubbles.slice(-8);el('liq').innerText="LIQ "+(o.S==="SELL"?"LONG":"SHORT")+" $"+fmt(qty*price/1000)+"k @ "+price;draw()};
 ws.onclose=()=>{if(!dead){setTimeout(liqWS,liqDelay);liqDelay=Math.min(20000,liqDelay*2)}};
}
every(smooth,1000);every(uc,ISFUT?15000:1000);
every(ub,"__SOURCE__"==="okx"?2000:1000);
every(ut,"__SOURCE__"==="okx"?2000:1000);
every(uby,3000);uc();ub();ut();uby();liqWS();liveWS();
</script>
"""
for k,val in [("__DISPLAY__","block" if showBook else "none"),("__WALL__","1" if showWall else "0"),
 ("__LIQ__","1" if showLiq else "0"),("__SYMBOL__",symbol),("__CANDLES__",json.dumps(candles)),
 ("__VOLUMES__",json.dumps(volumes)),("__MARKERS__",json.dumps(markerList)),
 ("__LINES__",json.dumps(lines)),("__VPV__",json.dumps(vpV)),("__VPF__",json.dumps(vpF)),
 ("__SOURCE__",source),("__CODE_LOWER__",code.lower()),("__CODE__",code),
 ("__TFSEC__",str(TFSEC[tf])),("__TF__",liveTf),("__BUCKET__",str(bucket))]:
 html=html.replace(k,val)
components.html(html,height=580)
st.caption(f"LIVE 1s smooth | VP Fixed date {fixedDate} | Closed OB only | Purple LIQ | Orange WHALE | ✓2EX")

if gex and showGex:
 rows=[[k,round(gex["callBy"].get(k,0)/1e6),round(gex["putBy"].get(k,0)/1e6),
  "★" if gex["target"] and abs(k-gex["target"])<.01 else ""]
  for k in sorted(set(gex["callBy"])|set(gex["putBy"]),reverse=True)
  if abs(k-gex["spot"])/gex["spot"]<=.03]
 st.subheader(f"{gexLabel} GEX {gex['expiry']}")
 st.dataframe(pd.DataFrame(rows,columns=["Strike","Call $M","Put $M",""]),use_container_width=True)

st.subheader("Prediction")
rows=[["BUY" if s["dir"]=="BULLISH" else "SELL",s["tf"],s["status"],str(s["tap"])+"%",
 str(s["prob"])+"%",f"{s['ratio']:.2f}x","FVG" if s["fvg"] else "-",
 round(s["entry"],2),round(s["sl"],2),round(s["tp"],2),s["tpName"],"1:"+str(round(s["rr"],1))]
 for s in likely]
if rows:
 st.dataframe(pd.DataFrame(rows,columns=["Signal","TF","Status","Tap","Rev","Ratio","FVG","Entry","SL","TP","TP Type","RR"]),
  use_container_width=True)
else: st.write("No likely OB yet")

st.subheader("OB Ratio")
rows=[["★" if s["likely"] else "",s["tf"],s["dir"],s["time"].strftime("%H:%M"),
 round(s["ageH"],1),round(s["obVol"],1),round(s["engVol"],1),f"{s['ratio']:.2f}x",
 str(s["tap"])+"%",str(s["prob"])+"%",s["touches"]]
 for s in sorted(signals,key=lambda z:z["tap"],reverse=True)[:8]]
if rows:
 st.dataframe(pd.DataFrame(rows,columns=["★","TF","Dir","Time","Age h","OB Vol","Eng Vol","Ratio","Tap","Rev","Touch"]),
  use_container_width=True)
else: st.write("No OB yet")