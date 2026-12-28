import streamlit as st
import requests, numpy as np, pandas as pd, json, io, re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import streamlit.components.v1 as components

st.set_page_config(layout="wide")
st.markdown("""<style>.block-container{padding:0.5rem}
div[data-testid="stDataFrame"]{font-size:12px}</style>""",unsafe_allow_html=True)

SYMBOLS={"BTCUSD":("binance","BTCUSDT"),"ETHUSD":("binance","ETHUSDT"),
"GOLD-XAU":("binance","XAUUSDT"),"GOLD-PAXG":("binance","PAXGUSDT"),
"US100":("okx","US100-USDT-SWAP"),"US30":("okx","US30-USDT-SWAP")}
TF={"M5":"5m","M15":"15m","H1":"1h"}; TFOKX={"M5":"5m","M15":"15m","H1":"1H"}

c1,c2=st.columns([3,1])
symbol=c1.selectbox("Symbol",list(SYMBOLS))
tf=c2.selectbox("TF",["M5","M15","H1"],index=0)
with st.popover("Menu"):
 showBook=st.checkbox("Order Book",False)
 showWall=st.checkbox("Walls + Absorption",True)
 showLiq=st.checkbox("Liquidation + Whale bubble",True)
 onlyLikely=st.checkbox("Only likely tap OB",True)
 showGex=st.checkbox("GEX Graph",True)
 showVP=st.checkbox("Volume Profile Visible Range",True)
 showFixedVP=st.checkbox("Volume Profile Fixed Range Today",True)
source,code=SYMBOLS[symbol]; isGold="GOLD" in symbol
FUT=code in ["BTCUSDT","ETHUSDT","XAUUSDT"]

def money(x):
 return f"${x/1e9:+.2f}B" if abs(x)>=1e9 else f"${x/1e6:+.0f}M"

def getData(t):
 if source=="binance":
  url="https://fapi.binance.com/fapi/v1/klines" if FUT else "https://data-api.binance.vision/api/v3/klines"
  d=requests.get(url,params={"symbol":code,"interval":TF[t],"limit":1000},timeout=10).json()
  if not isinstance(d,list) or not d: raise ValueError("Binance no data "+str(d)[:120])
  cols=["time","Open","High","Low","Close","Volume","ct","qv","tr","BuyVolume","bq","i"]
  df=pd.DataFrame(d,columns=cols)
 else:
  r=requests.get("https://www.okx.com/api/v5/market/candles",
   params={"instId":code,"bar":TFOKX[t],"limit":"300"},timeout=10).json()
  if not r.get("data"): raise ValueError("OKX no data "+str(r)[:120])
  df=pd.DataFrame(r["data"][::-1],columns=["time","Open","High","Low","Close","Volume","a","b","c"])
  vol=df["Volume"].astype(float)
  rng=(df["High"].astype(float)-df["Low"].astype(float)).replace(0,1)
  df["BuyVolume"]=vol*((df["Close"].astype(float)-df["Low"].astype(float))/rng).clip(0.05,0.95)
 df["time"]=pd.to_datetime(df["time"].astype(float),unit="ms",utc=True)
 df=df.set_index("time").tz_convert("Africa/Johannesburg")
 for col in ["Open","High","Low","Close","Volume","BuyVolume"]: df[col]=df[col].astype(float)
 df["SellVolume"]=df["Volume"]-df["BuyVolume"]; df["Delta"]=df["BuyVolume"]-df["SellVolume"]
 return df[~df.index.duplicated(keep="last")].sort_index()

def levelsOf(frame,label):
 hist,edges=np.histogram(frame["Close"],bins=60,weights=frame["Volume"])
 centers=(edges[:-1]+edges[1:])/2; poc=int(np.argmax(hist)); lo=hi=poc; vol=hist[poc]
 while vol<hist.sum()*0.70 and (lo>0 or hi<59):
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
 step=(hi-lo)/bins; buy=[0.0]*bins; sell=[0.0]*bins
 for _,r in frame.iterrows():
  idx=max(0,min(bins-1,int(((r["High"]+r["Low"]+r["Close"])/3-lo)/step)))
  buy[idx]+=float(r["BuyVolume"]); sell[idx]+=float(r["SellVolume"])
 total=[buy[i]+sell[i] for i in range(bins)]; poc=int(max(range(bins),key=lambda i:total[i]))
 return [{"price":lo+step*(i+0.5),"buy":buy[i],"sell":sell[i],"poc":i==poc}
         for i in range(bins) if total[i]>0]

@st.cache_data(ttl=300,show_spinner=False)
def stooq(sym):
 try:
  r=requests.get("https://stooq.com/q/l/",params={"s":sym,"f":"sd2t2ohlcv","h":"","e":"csv"},timeout=8)
  row=pd.read_csv(io.StringIO(r.text)).iloc[0]
  return float(row["Open"]),float(row["Close"])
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
def getCBOEGEX(ticker):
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
  maxDist=0.03 if ticker=="_SPX" else 0.04; callBy={}; putBy={}
  for exp,typ,strike,o in parsed:
   if exp!=want or abs(strike-spot)/spot>maxDist: continue
   gamma=float(o.get("gamma") or 0); oi=float(o.get("open_interest") or 0)
   if gamma<=0 or oi<=0: continue
   book=callBy if typ=="C" else putBy
   book[strike]=book.get(strike,0)+gamma*oi*100*spot*spot*0.01
  if not callBy or not putBy: return None