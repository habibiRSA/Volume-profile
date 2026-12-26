import streamlit as st, requests, numpy as np, pandas as pd, json
import yfinance as yf
import streamlit.components.v1 as components
st.set_page_config(layout="wide",page_title="ABSORBED")
st.markdown("<style>.stApp{background:#000;color:#fff}header{display:none}</style>",unsafe_allow_html=True)
SYMBOLS={"US100 (OKX)":("okx","US100-USDT-SWAP"),"US30 (OKX)":("okx","US30-USDT-SWAP"),"GOLD-PAXG (Binance)":("binance","PAXGUSDT"),"BTCUSD (Binance)":("binance","BTCUSDT"),"ETHUSD (Binance)":("binance","ETHUSDT"),"US100 CME NQ (Yahoo)":("yahoo","NQ=F"),"GOLD CME GC (Yahoo)":("yahoo","GC=F")}
c1,c2,c3=st.columns([4,2,1]); symbol=c1.selectbox("Symbol",list(SYMBOLS)); tf=c2.selectbox("TF",["M1","M5","M15","H1"],index=1)
with c3:
 st.write("")
 with st.popover("⋮"):
  show_book=st.checkbox("📖 Order Book",True); show_ob=st.checkbox("🧱 Order Blocks",True); show_eng=st.checkbox("🕯️ Valid Engulfing",True)
  st.markdown("**Levels from:**"); show_m1=st.checkbox("M1",False); show_m5=st.checkbox("M5",False); show_m15=st.checkbox("M15",True); show_h1=st.checkbox("H1",False); show_prev=st.checkbox("PrevDay 🎯",True)
  st.markdown("**Types:**"); show_hvn=st.checkbox("HVN",True); show_lvn=st.checkbox("LVN",True); show_poc=st.checkbox("POC",True); show_vah=st.checkbox("VAH",True); show_val=st.checkbox("VAL",True)
source,code=SYMBOLS[symbol]; BTF={"M1":"1m","M5":"5m","M15":"15m","H1":"1h"}; OTF=BTF; YTF={"M1":("1m","1d"),"M5":("5m","5d"),"M15":("15m","5d"),"H1":("60m","1mo")}

@st.cache_data(ttl=60,show_spinner=False)
def get_cached(source,code,t):
 if source=="binance":
  d=requests.get("https://data-api.binance.vision/api/v3/klines",params={"symbol":code,"interval":BTF[t],"limit":1000},timeout=10).json()
  df=pd.DataFrame(d,columns=["time","Open","High","Low","Close","Volume","ct","qv","tr","BuyVolume","bq","i"])
  df["time"]=pd.to_datetime(df["time"],unit="ms",utc=True); df=df.set_index("time").tz_convert("Africa/Johannesburg")
 elif source=="okx":
  d=requests.get("https://www.okx.com/api/v5/market/candles",params={"instId":code,"bar":OTF[t],"limit":"300"},timeout=10).json()["data"][::-1]
  df=pd.DataFrame(d,columns=["time","Open","High","Low","Close","Volume","a","b","c"])
  df["time"]=pd.to_datetime(df["time"].astype(float),unit="ms",utc=True); df=df.set_index("time").tz_convert("Africa/Johannesburg"); df["BuyVolume"]=df["Volume"].astype(float)/2
 else:
  df=yf.download(code,interval=YTF[t][0],period=YTF[t][1],progress=False,auto_adjust=True)
  if isinstance(df.columns,pd.MultiIndex): df.columns=df.columns.get_level_values(0)
  df=df.dropna()
  if df.index.tz is None: df.index=df.index.tz_localize("UTC")
  df.index=df.index.tz_convert("Africa/Johannesburg"); df["BuyVolume"]=df["Volume"]/2
 for col in ["Open","High","Low","Close","Volume","BuyVolume"]: df[col]=df[col].astype(float)
 df["SellVolume"]=df["Volume"]-df["BuyVolume"]; return df
def get(t): return get_cached(source,code,t)

def make_levels(df,label,bins=60):
 hist,edges=np.histogram(df["Close"],bins=bins,weights=df["Volume"]); buy,_=np.histogram(df["Close"],bins=bins,weights=df["BuyVolume"])
 centers=(edges[:-1]+edges[1:])/2; poc=int(np.argmax(hist)); lo=hi=poc; vol=hist[poc]
 while vol<hist.sum()*0.70 and (lo>0 or hi<bins-1):
  if (hist[hi+1] if hi<bins-1 else -1)>=(hist[lo-1] if lo>0 else -1): hi+=1; vol+=hist[hi]
  else: lo-=1; vol+=hist[lo]
 def info(i,typ):
  sub=df[(df["Close"]>=edges[i])&(df["Close"]<=edges[i+1])]
  if sub.empty: return None
  return {"type":f"{label} {typ}","price":float(centers[i]),"low":float(edges[i]),"high":float(edges[i+1]),"vol":float(hist[i]),"buy%":float(buy[i]/hist[i]*100 if hist[i] else 50),"start":sub.index[0],"peak":sub["Volume"].idxmax()}
 levels=[info(poc,"POC"),info(hi,"VAH"),info(lo,"VAL")]
 for i in range(1,bins-1):
  if hist[i]>hist[i-1] and hist[i]>hist[i+1] and hist[i]>hist.mean(): levels.append(info(i,"HVN"))
  if hist[i]<hist[i-1] and hist[i]<hist[i+1] and hist[i]<hist.mean()*0.7: levels.append(info(i,"LVN"))
 keep=[l for l in levels if l and any(x in l["type"] for x in ["POC","VAH","VAL"])]
 keep+=sorted([l for l in levels if l and "HVN" in l["type"]],key=lambda x:x["vol"],reverse=True)[:3]
 keep+=sorted([l for l in levels if l and "LVN" in l["type"]],key=lambda x:x["vol"])[:3]
 return keep

df=get(tf); d15=get("M15"); price=float(df["Close"].iloc[-1]); levels=[]
for label,show in {"M1":show_m1,"M5":show_m5,"M15":show_m15,"H1":show_h1}.items():
 if show:
  try: levels+=make_levels(get(label),label)
  except Exception: pass
if show_prev:
 try:
  days=sorted(set(d15.index.date))
  if len(days)>=2:
   yday=d15[d15.index.date==days[-2]]; today=d15[d15.index.date==days[-1]]
   for l in make_levels(yday,"PrevDay"):
    touched=bool(((today["Low"]<=l["price"])&(today["High"]>=l["price"])).any()) if not today.empty else False
    l["type"]+=" 🎯NAKED" if not touched else " (filled)"
    if not touched: levels.append(l)
 except Exception: pass
if not levels: levels=make_levels(d15,"M15")
levels=[l for l in levels if any(k in l["type"] and v for k,v in {"HVN":show_hvn,"LVN":show_lvn,"POC":show_poc,"VAH":show_vah,"VAL":show_val}.items())]
for l in levels:
 l["dist"]=price-l["price"]; recent=d15["Close"].tail(3)
 broken=(l["price"]<price and bool((recent<l["low"]).all())) or (l["price"]>price and bool((recent>l["high"]).all()))
 l["valid"]=not broken and abs(l["dist"])/price<0.03
valid=[l for l in levels if l["valid"]]
above=sorted([l for l in valid if l["price"]>price],key=lambda x:x["price"]); below=sorted([l for l in valid if l["price"]<price],key=lambda x:x["price"],reverse=True)
next_up=above[0] if above else None; next_down=below[0] if below else None
bias="NEUTRAL ⚪"; tp=[l for l in valid if "POC" in l["type"]]
if tp: bias="BULLISH 🟢" if price>min(tp,key=lambda x:abs(x["dist"]))["price"] else "BEARISH 🔴"
st.markdown(f"## {symbol} {price:,.2f} | Bias: {bias}")
if next_up and next_down:
 if "BULLISH" in bias: st.success(f"🎯 SIGNAL: UP to {next_up['type']} {next_up['price']:,.2f} ({abs(next_up['dist']):.0f} pts) | Invalid below {next_down['price']:,.2f}")
 elif "BEARISH" in bias: st.error(f"🎯 SIGNAL: DOWN to {next_down['type']} {next_down['price']:,.2f} ({abs(next_down['dist']):.0f} pts) | Invalid above {next_up['price']:,.2f}")
 st.info(f"🟢 LONG {next_down['price']:,.2f} SL {next_down['low']:,.2f} TP {next_up['price']:,.2f} | 🔴 SHORT {next_up['price']:,.2f} SL {next_up['high']:,.2f} TP {next_down['price']:,.2f}")

view=df.tail(200).copy()
view["Body"]=(view["Close"]-view["Open"]).abs()
avg_body=view["Body"].rolling(20,min_periods=1).mean().fillna(view["Body"].mean())
vol_q=float(view["Volume"].quantile(0.75))
def near_level(p): return any(abs(p-l["price"])/price<0.002 for l in valid)

obs=[]; engs=[]
try:
 if show_ob:
  for i in range(2,len(view)-1):
   prev=view.iloc[i-1]; curr=view.iloc[i]
   bull_ob=prev["Close"]<prev["Open"] and curr["Close"]>curr["Open"] and curr["Body"]>avg_body.iloc[i]*1.5 and curr["Close"]>prev["High"]
   bear_ob=prev["Close"]>prev["Open"] and curr["Close"]<curr["Open"] and curr["Body"]>avg_body.iloc[i]*1.5 and curr["Close"]<prev["Low"]
   if bull_ob or bear_ob:
    after=view.iloc[i+1:]
    touches=int(((after["Low"]<=prev["High"])&(after["High"]>=prev["Low"])).sum()) if not after.empty else 0
    score=int(sum([bool(prev["Volume"]>=vol_q or curr["Volume"]>=vol_q),near_level((prev["High"]+prev["Low"])/2),bool(curr["Body"]>avg_body.iloc[i]*2),touches<=1]))
    obs.append({"kind":"BULLISH" if bull_ob else "BEARISH","time":view.index[i-1],"high":float(prev["High"]),"low":float(prev["Low"]),"score":score,"valid":score>=3,"touches":touches})
  obs=obs[-4:]
  for ob in obs: st.write(f"{'🟢' if ob['kind']=='BULLISH' else '🔴'} **{ob['kind']} OB** {ob['low']:,.2f}-{ob['high']:,.2f} | {'VALID ✅' if ob['valid'] else 'INVALID ❌'} {ob['score']}/4 | Touches {ob['touches']} | {ob['time'].strftime('%d %b %H:%M')}")
except Exception as e: st.warning(f"OB detector skipped: {e}")

try:
 if show_eng:
  for i in range(1,len(view)):
   prev=view.iloc[i-1]; curr=view.iloc[i]
   bull=prev["Close"]<prev["Open"] and curr["Close"]>curr["Open"] and curr["Close"]>=prev["Open"] and curr["Open"]<=prev["Close"]
   bear=prev["Close"]>prev["Open"] and curr["Close"]<curr["Open"] and curr["Close"]<=prev["Open"] and curr["Open"]>=prev["Close"]
   if bull or bear:
    rng=float(curr["High"]-curr["Low"]) or 1.0
    strength=float((curr["Close"]-curr["Low"])/rng) if bull else float((curr["High"]-curr["Close"])/rng)
    vol_side=bool(curr["BuyVolume"]>curr["SellVolume"]) if bull else bool(curr["SellVolume"]>curr["BuyVolume"])
    if source!="binance": vol_side=bool(curr["Volume"]>=vol_q)
    score=int(sum([bool(curr["Body"]>avg_body.iloc[i]),bool(curr["Volume"]>=vol_q),vol_side,near_level(float(curr["Close"])),strength>0.7]))
    if score>=4: engs.append({"kind":"BULL" if bull else "BEAR","time":view.index[i],"score":score})
  engs=engs[-6:]
  for e in engs: st.write(f"{'🟢' if e['kind']=='BULL' else '🔴'} **VALID {e['kind']} ENGULFING** {e['score']}/5 | {e['time'].strftime('%d %b %H:%M')}")
except Exception as e: st.warning(f"Engulfing detector skipped: {e}")

candles=[{"time":int(t.timestamp()),"open":float(r["Open"]),"high":float(r["High"]),"low":float(r["Low"]