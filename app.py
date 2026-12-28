import streamlit as st
import requests, numpy as np, pandas as pd, json, io, re, statistics
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import streamlit.components.v1 as components

st.set_page_config(layout="wide")
st.markdown("<style>.block-container{padding:.5rem}</style>",unsafe_allow_html=True)
SYMBOLS={
 "BTCUSD":("BTC-USDT-SWAP","BTCUSDT"),"ETHUSD":("ETH-USDT-SWAP","ETHUSDT"),
 "GOLD-XAU":("XAU-USDT-SWAP","XAUUSDT"),"GOLD-PAXG":("PAXG-USDT","PAXGUSDT"),
 "US100":("US100-USDT-SWAP",""),"US30":("US30-USDT-SWAP","")}
TFOKX={"M5":"5m","M15":"15m","H1":"1H"}
c1,c2,c3=st.columns([3,1,1])
symbol=c1.selectbox("Symbol",list(SYMBOLS),index=2)
tf=c2.selectbox("TF",["M5","M15","H1"],index=1)
refresh=c3.button("↻ Refresh")
with st.popover("Menu"):
 showBook=st.checkbox("Order Book",False); showWall=st.checkbox("Walls",True)
 showLiq=st.checkbox("Liquidation + Whale",True); onlyLikely=st.checkbox("Only likely OB",True)
 showGex=st.checkbox("GEX Bias",True); showVP=st.checkbox("VP Visible",True)
 showFixedVP=st.checkbox("VP Fixed Today",True)
code,bybitCode=SYMBOLS[symbol]; isGold="GOLD" in symbol
nowSA=datetime.now(ZoneInfo("Africa/Johannesburg"))
def money(x): return f"${x/1e9:+.2f}B" if abs(x)>=1e9 else f"${x/1e6:+.0f}M"

@st.cache_data(ttl=20,show_spinner=False)
def getData(code,t):
 rows=[]
 for ep in ["history-candles","candles"]:
  r=requests.get(f"https://www.okx.com/api/v5/market/{ep}",
   params={"instId":code,"bar":TFOKX[t],"limit":"300"},timeout=10).json()
  if r.get("data"): rows+=r["data"]
 if not rows: raise ValueError("OKX no data for "+code)
 df=pd.DataFrame(rows,columns=["time","Open","High","Low","Close","Volume","a","b","c"])
 df=df.drop_duplicates("time",keep="last")
 vol=df["Volume"].astype(float); rng=(df["High"].astype(float)-df["Low"].astype(float)).replace(0,1)
 # BuyVolume only for VP colour split, NOT used as CVD anymore
 df["BuyVolume"]=vol*((df["Close"].astype(float)-df["Low"].astype(float))/rng).clip(.05,.95)
 df["time"]=pd.to_datetime(df["time"].astype(float),unit="ms",utc=True)
 df=df.set_index("time").tz_convert("Africa/Johannesburg")
 for col in ["Open","High","Low","Close","Volume","BuyVolume"]: df[col]=df[col].astype(float)
 df["SellVolume"]=df["Volume"]-df["BuyVolume"]
 return df[~df.index.duplicated(keep="last")].sort_index()

if refresh:
 getData.clear(); st.rerun()

def levelsOf(frame,label):
 if len(frame)<5: return []
 # Range-distributed VP: spread each candle volume across its high-low bins
 lo,hi=float(frame["Low"].min()),float(frame["High"].max())
 if hi<=lo: return []
 bins=60; step=(hi-lo)/bins; hist=np.zeros(bins)
 for _,r in frame.iterrows():
  a=max(0,int((r["Low"]-lo)/step)); b=min(bins-1,int((r["High"]-lo)/step))
  if b>=a: hist[a:b+1]+=r["Volume"]/(b-a+1)
 centers=lo+step*(np.arange(bins)+.5); poc=int(np.argmax(hist))
 a=b=poc; vol=hist[poc]
 while vol<hist.sum()*.7 and (a>0 or b<bins-1):
  up=hist[b+1] if b<bins-1 else -1; dn=hist[a-1] if a>0 else -1
  if up>=dn: b+=1; vol+=hist[b]
  else: a-=1; vol+=hist[a]
 return [{"type":label+" POC","price":float(centers[poc])},
  {"type":label+" VAH","price":float(centers[b])},
  {"type":label+" VAL","price":float(centers[a])}]

def profileOf(frame,bins=40):
 if len(frame)==0: return []
 lo,hi=float(frame["Low"].min()),float(frame["High"].max())
 if hi<=lo: return []
 step=(hi-lo)/bins; buy=np.zeros(bins); sell=np.zeros(bins)
 for _,r in frame.iterrows():
  a=max(0,int((r["Low"]-lo)/step)); b=min(bins-1,int((r["High"]-lo)/step))
  if b<a: continue
  buy[a:b+1]+=r["BuyVolume"]/(b-a+1); sell[a:b+1]+=r["SellVolume"]/(b-a+1)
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
 # Bias only, no precise target. QQQ for US100, GLD for Gold, SPX for US30
 try:
  d=requests.get("https://cdn.cboe.com/api/global/delayed_quotes/options/"+ticker+".json",
   timeout=15,headers={"User-Agent":"Mozilla/5.0"}).json()["data"]
  spot=float(d["current_price"]); today=datetime.now(ZoneInfo("America/New_York")).date(); parsed=[]
  for o in d["options"]:
   m=re.search(r"(\d{6})([CP])(\d{8})$",o["option"])
   if m: parsed.append((datetime.strptime(m.group(1),"%y%m%d").date(),m.group(2),int(m.group(3))/1000,o))
  oi={}
  for exp,typ,strike,o in parsed:
   if today<=exp<=today+timedelta(days=21): oi[exp]=oi.get(exp,0)+float(o.get("open_interest") or 0)
  if not oi: return None
  want=max(oi,key=lambda k:oi[k])
  callBy={}; putBy={}
  for exp,typ,strike,o in parsed:
   if exp!=want or abs(strike-spot)/spot>.04: continue
   gamma=float(o.get("gamma") or 0); oiv=float(o.get("open_interest") or 0)
   if gamma<=0 or oiv<=0: continue
   book=callBy if typ=="C" else putBy
   book[strike]=book.get(strike,0)+gamma*oiv*100*spot*spot*.01
  if not callBy or not putBy: return None
  callTot,putTot=sum(callBy.values()),sum(putBy.values())
  dominant="PUT" if putTot>callTot else "CALL"
  ratio=max(callTot,putTot)/max(min(callTot,putTot),1)
  return {"spot":spot,"callTot":callTot,"putTot":putTot,"balance":callTot-putTot,
   "dominant":dominant,"ratio":ratio,"callBy":callBy,"putBy":putBy,"expiry":str(want)}
 except Exception: return None

@st.cache_data(ttl=60,show_spinner=False)
def getPos(code,bybitCode):
 pos={"funding":0,"longPct":50,"taker":1,"src":"OKX","oiUsd":0,"oiChg":0,
  "fundOkx":0,"fundBybit":0,"crowd":0}
 try:
  fr=requests.get("https://www.okx.com/api/v5/public/funding-rate",params={"instId":code},timeout=8).json()
  if fr.get("data"): pos["fundOkx"]=float(fr["data"][0]["fundingRate"])*100; pos["funding"]=pos["fundOkx"]
 except Exception: pass
 try:
  oi=requests.get("https://www.okx.com/api/v5/public/open-interest",
   params={"instType":"SWAP","instId":code},timeout=8).json()
  if oi.get("data"): pos["oiUsd"]=float(oi["data"][0].get("oiUsd") or 0)
 except Exception: pass
 try:
  hist=requests.get("https://www.okx.com/api/v5/rubik/stat/contracts/open-interest-history",
   params={"ccy":code.split("-")[0],"period":"5m"},timeout=8).json()
  if hist.get("data") and len(hist["data"])>=12:
   new=float(hist["data"][0][1]); old=float(hist["data"][11][1])
   if old: pos["oiChg"]=(new-old)/old*100
 except Exception: pass
 try:
  ls=requests.get("https://www.okx.com/api/v5/rubik/stat/contracts/long-short-account-ratio",
   params={"ccy":code.split("-")[0],"period":"5m"},timeout=8).json()
  if ls.get("data"):
   r=float(ls["data"][0][1]); pos["longPct"]=r/(1+r)*100
 except Exception: pass
 try:
  tk=requests.get("https://www.okx.com/api/v5/rubik/stat/taker-volume",
   params={"ccy":code.split("-")[0],"instType":"CONTRACTS","period":"5m"},timeout=8).json()
  if tk.get("data"):
   buy,sell=float(tk["data"][0][1]),float(tk["data"][0][2])
   if sell>0: pos["taker"]=buy/sell
 except Exception: pass
 if bybitCode and "SWAP" in code:
  try:
   by=requests.get("https://api.bybit.com/v5/market/tickers",
    params={"category":"linear","symbol":bybitCode},timeout=8).json()
   if by.get("result",{}).get("list"):
    pos["fundBybit"]=float(by["result"]["list"][0]["fundingRate"])*100
    funds=[x for x in [pos["fundOkx"],pos["fundBybit"]] if x!=0]
    if funds: pos["funding"]=statistics.median(funds); pos["src"]="OKX+Bybit"
  except Exception: pass
 crowd=max(-25,min(25,pos["funding"]*700))+max(-25,min(25,(pos["longPct"]-50)*1.7))\
  +max(-10,min(10,(pos["taker"]-1)*35))
 pos["crowd"]=int(max(-85,min(85,round(crowd)))); return pos

try: data={t:getData(code,t).copy() for t in TFOKX}
except Exception as e: st.error("Data error: "+str(e)); st.stop()
df,d15,h1=data[tf],data["M15"],data["H1"]; price=float(df["Close"].iloc[-1])
today=df.index[-1].date(); days=sorted(set(d15.index.date))
prev=days[-2] if len(days)>=2 else None
marketClosed=(nowSA.date()-today).days>=1 and symbol in ["US100","US30"]
levels=levelsOf(d15[d15.index.date>=(prev or today)],"M15")
prevHigh=prevLow=None
if prev:
 yday,tod=d15[d15.index.date==prev],d15[d15.index.date==today]
 prevHigh,prevLow=float(yday["High"].max()),float(yday["Low"].min())
 levels+=[{"type":"PrevDay High","price":prevHigh},{"type":"PrevDay Low","price":prevLow}]
 for l in levelsOf(yday,"PrevDay"):
  if not bool(((tod["Low"]<=l["price"])&(tod["High"]>=l["price"])).any()):
   l["type"]+=" NAKED"; levels.append(l)
valid=[l for l in levels if abs(price-l["price"])/price<.03]
near=lambda p:any(abs(p-l["price"])/price<.002 for l in valid)
# HTF bias: H1 EMA50 + session VWAP + POC
ema50=float(h1["Close"].ewm(span=50,adjust=False).mean().iloc[-1])
todFrame=d15[d15.index.date==today]
if len(todFrame)<10 and prev: todFrame=d15[d15.index.date==prev]
tpv=((todFrame["High"]+todFrame["Low"]+todFrame["Close"])/3*todFrame["Volume"]).sum()
vwap=float(tpv/todFrame["Volume"].sum()) if todFrame["Volume"].sum() else price
poc=[l for l in levels if l["type"]=="M15 POC"]
biasScore=(1 if price>ema50 else -1)+(1 if price>vwap else -1)+\
 (1 if poc and price>poc[0]["price"] else -1 if poc else 0)
bias="BULLISH" if biasScore>=2 else "BEARISH" if biasScore<=-2 else "NEUTRAL"
pos=getPos(code,bybitCode); gold=goldData() if isGold else None
if gold: gold=dict(gold); gold["premium"]=price-gold["xau"] if gold["xau"] else 0
gexTicker="QQQ" if symbol=="US100" else "SPX" if symbol=="US30" else "GLD" if isGold else None
gex=getGEX(gexTicker) if gexTicker else None
gexBias="NONE"
if gex and gex["ratio"]>=1.8 and max(gex["callTot"],gex["putTot"])>20e6:
 gexBias="BEARISH" if gex["dominant"]=="PUT" else "BULLISH"
session="MARKET CLOSED" if marketClosed else "London" if 9<=nowSA.hour<12 else "NY/COMEX" if 15<=nowSA.hour<18 else "Asian chop"
# OI vs price label, 1h approx
price1h=float(d15["Close"].iloc[-5]) if len(d15)>=5 else price
oiLabel="OI up + price up = new longs" if pos["oiChg"]>0 and price>price1h else \
 "OI up + price down = new shorts" if pos["oiChg"]>0 and price<price1h else \
 "OI down + price up = short covering" if pos["oiChg"]<0 and price>price1h else \
 "OI down + price down = long closing" if pos["oiChg"]<0 else "OI flat"
st.markdown(f"## {symbol} {price:,.2f} {bias}")
st.caption(f"HTF EMA50 {ema50:,.2f} | VWAP {vwap:,.2f} | POC {poc[0]['price']:,.2f} | {session} | {nowSA.strftime('%H:%M:%S')} SAST"
 if poc else f"HTF EMA50 {ema50:,.2f} | VWAP {vwap:,.2f} | {session}")
st.caption(f"Funding {pos['funding']:+