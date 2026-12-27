import streamlit as st
import requests
import numpy as np
import pandas as pd
import json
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
 showLiq = st.checkbox("Liquidation bubble",True)
 onlyLikely = st.checkbox("Only likely tap OB",True)
source,code = SYMBOLS[symbol]

def getData(t):
 if source=="binance":
  d = requests.get("https://data-api.binance.vision/api/v3/klines",
   params={"symbol":code,"interval":TF[t],"limit":1000},
   timeout=10).json()
  cols=["time","Open","High","Low","Close","Volume",
        "ct","qv","tr","BuyVolume","bq","i"]
  df=pd.DataFrame(d,columns=cols)
 else:
  r=requests.get("https://www.okx.com/api/v5/market/candles",
   params={"instId":code,"bar":TFOKX[t],"limit":"300"},
   timeout=10).json()
  cols=["time","Open","High","Low","Close","Volume","a","b","c"]
  df=pd.DataFrame(r["data"][::-1],columns=cols)
  df["BuyVolume"]=df["Volume"].astype(float)/2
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

try:
 data={t:getData(t) for t in TF}
except Exception as e:
 st.error("Data error: "+str(e)); st.stop()
df=data[tf]; d15=data["M15"]
price=float(df["Close"].iloc[-1])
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
poc=min(valid,key=lambda z:abs(price-z["price"])) if valid else None
bias="BULLISH" if poc and price>poc["price"] else "BEARISH"
def nearLevel(p):
 return any(abs(p-l["price"])/price<0.002 for l in valid)

# CVD + divergence, M15 today
tod15=d15[d15.index.date==today].copy()
tod15["CVD"]=tod15["Delta"].cumsum()
cvd=float(tod15["CVD"].iloc[-1]) if len(tod15) else 0
cvdDiv="NONE"
if len(tod15)>=10:
 recent=tod15.tail(10); before=tod15.iloc[-20:-10]
 if len(before):
  if recent["High"].max()>before["High"].max() and \
     recent["CVD"].max()<before["CVD"].max():
   cvdDiv="BEARISH, price HH CVD LH"
  if recent["Low"].min()<before["Low"].min() and \
     recent["CVD"].min()>before["CVD"].min():
   cvdDiv="BULLISH, price LL CVD HL"

def getPositioning():
 pos={"oi":0,"funding":0,"longPct":50,"taker":1,"src":"neutral"}
 try:
  if source=="binance" and code in ["BTCUSDT","ETHUSDT"]:
   b="https://fapi.binance.com"
   oi=requests.get(b+"/futures/data/openInterestHist",
    params={"symbol":code,"period":"5m","limit":12},
    timeout=10).json()
   if len(oi)>=2:
    old=float(oi[0]["sumOpenInterest"])
    pos["oi"]=(float(oi[-1]["sumOpenInterest"])-old)/old*100
   fr=requests.get(b+"/fapi/v1/premiumIndex",
    params={"symbol":code},timeout=10).json()
   pos["funding"]=float(fr["lastFundingRate"])*100
   ls=requests.get(b+"/futures/data/globalLongShortAccountRatio",
    params={"symbol":code,"period":"5m","limit":1},
    timeout=10).json()
   if ls: pos["longPct"]=float(ls[-1]["longAccount"])*100
   tk=requests.get(b+"/futures/data/takerlongshortRatio",
    params={"symbol":code,"period":"5m","limit":1},
    timeout=10).json()
   if tk: pos["taker"]=float(tk[-1]["buySellRatio"])
   pos["src"]="Binance Futures"
  elif source=="okx":
   b="https://www.okx.com"
   fr=requests.get(b+"/api/v5/public/funding-rate",
    params={"instId":code},timeout=10).json()
   if fr.get("data"):
    pos["funding"]=float(fr["data"][0]["fundingRate"])*100
   ccy=code.split("-")[0]
   ls=requests.get(b+"/api/v5/rubik/stat/contracts/long-short-account-ratio",
    params={"ccy":ccy,"period":"5m"},timeout=10).json()
   if ls.get("data"):
    r=float(ls["data"][0][1]); pos["longPct"]=r/(1+r)*100
   pos["src"]="OKX"
 except Exception:
  pass
 return pos
pos=getPositioning()
st.markdown(f"## {symbol} {price:,.2f} {bias}")
st.caption(f"OI 1h {pos['oi']:+.2f}% | Funding {pos['funding']:+.4f}% | "
 f"Long {pos['longPct']:.0f}% | Taker {pos['taker']:.2f} | "
 f"CVD {cvd:,.0f} | Divergence: {cvdDiv}")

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
  # FVG check next candle
  fvg=False
  if i+1<len(view):
   n=view.iloc[i+1]
   fvg=bool(n["Low"]>p["High"]) if bull else bool(n["High"]<p["Low"])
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
 if s["dir"]=="BEARISH":
  if pos["funding"]>0.03: prob+=8
  if pos["longPct"]>65: prob+=7
  if pos["taker"]<0.9: prob+=5
  if cvdDiv.startswith("BEARISH"): prob+=10
  if pos["funding"]<-0.03: prob-=8
 else:
  if pos["funding"]<-0.03: prob+=8
  if pos["longPct"]<35: prob+=7
  if pos["taker"]>1.1: prob+=5
  if cvdDiv.startswith("BULLISH"): prob+=10
  if pos["funding"]>0.03: prob-=8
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
 else:
  sl=s["high"]; side="SELL"
  tg=[l for l in valid if l["price"]<entry-abs(sl-entry)]
  target=max(tg,key=lambda z:z["price"]) if tg else None
  tp=target["price"] if target else entry-2*abs(sl-entry)
 rr=abs(tp-entry)/(abs(entry-sl) or 1)
 s.update({"entry":entry,"sl":sl,"tp":tp,"rr":rr,
           "tpName":target["type"] if target else "2R"})
 if s["tap"]>=75 and s["prob"]>=70 and s["ratio"]>=1.3 \
    and s["touches"]<=1 and rr>=1.2:
  trades.append({"side":side,"tf":s["tf"],"entry":entry,
   "sl":sl,"tp":tp,"rr":rr,"prob":s["prob"],"signal":s})
for tr in trades:
 st.success(f"🔥 {tr['side']} {tr['tf']} Entry {tr['entry']:,.2f} "
  f"SL {tr['sl']:,.2f} TP {tr['tp']:,.2f} RR 1:{tr['rr']:.1f} "
  f"Prob {tr['prob']}%")
if likely and not trades:
 for s in likely:
  st.warning(f"★ {s['dir']} OB {s['tf']} Tap {s['tap']}% "
   f"Reversal {s['prob']}% Ratio {s['ratio']:.2f}x WAIT, no high prob trade yet")

view=df.tail(160)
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
draw=[s for s in signals if s["day"]=="Today" and s["tf"]==tf]
if onlyLikely: draw=[s for s in draw if s["likely"]]
for s in likely:
 if s not in draw: draw.append(s)
for s in draw:
 col="#089981" if s["dir"]=="BULLISH" else "#f23645"
 title=(f"★ TAP {s['tap']}% {s['ratio']:.2f}x {s['tf']} OB"
        if s["likely"] else f"{s['dir']} OB {s