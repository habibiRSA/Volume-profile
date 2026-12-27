import streamlit as st
import requests
import numpy as np
import pandas as pd
import json
import io
import re
from datetime import datetime, timezone, timedelta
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
source,code = SYMBOLS[symbol]
isGold = "GOLD" in symbol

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
  today=datetime.now(timezone.utc).date()
  parsed=[]
  for o in d["options"]:
   m=re.search(r"(\d{6})([CP])(\d{8})$",o["option"])
   if not m: continue
   exp=datetime.strptime(m.group(1),"%y%m%d").date()
   parsed.append((exp,m.group(2),int(m.group(3))/1000,o))
  if ticker=="_SPX":
   want=today
  else:
   future=sorted(set(e for e,_,_,_ in parsed
    if today<=e<=today+timedelta(days=21)))
   if not future: return None
   want=future[0]
  callBy={}; putBy={}
  for exp,typ,strike,o in parsed:
   if exp!=want: continue
   if abs(strike-spot)/spot>0.05: continue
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
nowHour=df.index[-1].hour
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
bias="NEUTRAL"
if poc:
 bias="BULLISH" if price>poc["price"] else "BEARISH"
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
     recent["CVD"].