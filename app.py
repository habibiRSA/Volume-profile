import streamlit as st
import requests
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime
from zoneinfo import ZoneInfo
st.set_page_config(layout="wide")
SYMBOLS={"GOLD-XAU":"XAU-USDT-SWAP",
"US100":"US100-USDT-SWAP","US30":"US30-USDT-SWAP",
"BTCUSD":"BTC-USDT-SWAP","ETHUSD":"ETH-USDT-SWAP"}
TF={"M1":"1m","M5":"5m","M15":"15m","H1":"1H"}
c1,c2=st.columns([3,1])
symbol=c1.selectbox("Symbol",list(SYMBOLS))
tf=c2.selectbox("TF",["M5","M15","H1"],index=1)
code=SYMBOLS[symbol]
@st.cache_data(ttl=1,show_spinner=False)
def getData(inst,t):
 rows=[]
 for ep in ["history-candles","candles"]:
  url="https://www.okx.com/api/v5/market/"+ep
  par={"instId":inst,"bar":TF[t],"limit":"300"}
  r=requests.get(url,params=par,timeout=5).json()
  if r.get("data"):
   rows+=r["data"]
 cols=["time","Open","High","Low","Close",
 "Volume","a","b","c"]
 df=pd.DataFrame(rows,columns=cols)
 df=df.drop_duplicates("time",keep="last")
 df["time"]=pd.to_datetime(df["time"].astype(float),
 unit="ms",utc=True)
 df=df.set_index("time")
 df=df.tz_convert("Africa/Johannesburg")
 for col in ["Open","High","Low","Close","Volume"]:
  df[col]=df[col].astype(float)
 df=df[~df.index.duplicated(keep="last")]
 return df.sort_index()
def levelsOf(frame,label):
 if len(frame)<5:
  return []
 lo=float(frame["Low"].min())
 hi=float(frame["High"].max())
 bins=60
 step=(hi-lo)/bins
 hist=np.zeros(bins)
 for _,r in frame.iterrows():
  a=max(0,int((r["Low"]-lo)/step))
  b=min(bins-1,int((r["High"]-lo)/step))
  hist[a:b+1]+=r["Volume"]/(b-a+1)
 centers=lo+step*(np.arange(bins)+.5)
 poc=int(np.argmax(hist))
 a=b=poc
 vol=hist[poc]
 while vol<hist.sum()*.7:
  if a<=0 and b>=bins-1:
   break
  up=hist[b+1] if b<bins-1 else -1
  dn=hist[a-1] if a>0 else -1
  if up>=dn:
   b+=1
   vol+=hist[b]
  else:
   a-=1
   vol+=hist[a]
 return [[label+" POC",float(centers[poc])],
 [label+" VAH",float(centers[b])],
 [label+" VAL",float(centers[a])]]
def isEngulf(p,c,d):
 if d=="BEARISH":
  return bool(p.Close>p.Open and c.Close<c.Open
  and c.Open>=p.Close and c.Close<=p.Open)
 return bool(p.Close<p.Open and c.Close>p.Open
 and c.Open<=p.Close and c.Close>=p.Open)
@st.fragment(run_every=1)
def live():
 now=datetime.now(ZoneInfo("Africa/Johannesburg"))
 try:
  data={}
  for t in TF:
   data[t]=getData(code,t)
 except Exception as e:
  st.error(str(e))
  return
 df=data[tf]
 d15=data["M15"]
 h1=data["H1"]
 price=float(df.Close.iloc[-1])
 today=df.index[-1].date()
 days=sorted(set(d15.index.date))
 prev=days[-2] if len(days)>1 else None
 ema50=float(h1.Close.ewm(span=50).mean().iloc[-1])
 tod=d15[d15.index.date==today]
 if len(tod)<10 and prev:
  tod=d15[d15.index.date==prev]
 typ=(tod.High+tod.Low+tod.Close)/3
 vwap=float((typ*tod.Volume).sum()/tod.Volume.sum())
 start=prev if prev else today
 levels=levelsOf(d15[d15.index.date>=start],"M15")
 prevHigh=prevLow=None
 if prev:
  y=d15[d15.index.date==prev]
  prevHigh=float(y.High.max())
  prevLow=float(y.Low.min())
  levels.append(["PrevDay High",prevHigh])
  levels.append(["PrevDay Low",prevLow])
  for name,lev in levelsOf(y,"PrevDay"):
   hit=(tod.Low<=lev)&(tod.High>=lev)
   if not bool(hit.any()):
    levels.append([name+" NAKED",lev])
 levels.append(["VWAP",vwap])
 levels.append(["H1 EMA50",ema50])
 valid=[]
 for x in levels:
  if abs(price-x[1])/price<.03:
   valid.append(x)
 poc=price
 for x in levels:
  if x[0]=="M15 POC":
   poc=x[1]
 sb=0
 sb+=1 if price>ema50 else -1
 sb+=1 if price>vwap else -1
 sb+=1 if price>poc else -1
 bias="NEUTRAL"
 if sb>=2:
  bias="BULLISH"
 if sb<=-2:
  bias="BEARISH"
 def near(p):
  for x in valid:
   if abs(p-x[1])/price<.002:
    return True
  return False
 st.subheader(symbol+" "+tf+" "+
 format(price,",.2f")+" "+bias)
 st.caption("EMA50 "+format(ema50,",.2f")+
 " | VWAP "+format(vwap,",.2f")+
 " | POC "+format(poc,",.2f")+
 " | "+now.strftime("%H:%M:%S"))
 view=df.tail(100).copy()
 view["EMA50"]=view.Close.ewm(span=50).mean()
 fig=make_subplots(rows=2,cols=1,shared_xaxes=True,
 row_heights=[.85,.15],vertical_spacing=.01)
 fig.add_trace(go.Candlestick(x=view.index,
 open=view.Open,high=view.High,low=view.Low,
 close=view.Close,name="",whiskerwidth=.25,
 increasing_line_color="#089981",
 increasing_fillcolor="#089981",
 increasing_line_width=1,
 decreasing_line_color="#f23645",
 decreasing_fillcolor="#f23645",
 decreasing_line_width=1),row=1,col=1)
 fig.add_trace(go.Scatter(x=view.index,y=view.EMA50,
 line=dict(color="#2962ff",width=1)),row=1,col=1)
 colors=[]
 for _,r in view.iterrows():
  if r.Close>=r.Open:
   colors.append("rgba(8,153,129,.45)")
  else:
   colors.append("rgba(242,54,69,.45)")
 fig.add_trace(go.Bar(x=view.index,y=view.Volume,
 marker_color=colors,marker_line_width=0),
 row=2,col=1)
 for name,lev in valid:
  if name in ["M15 VAH","M15 VAL","H1 EMA50"]:
   continue
  color="#787b86"
  if "POC" in name:
   color="#ff9800"
  if "NAKED" in name:
   color="#9c27b0"
  if name=="VWAP":
   color="#2962ff"
  fig.add_hline(y=lev,row=1,col=1,line_color=color,
  line_dash="dot",line_width=1,
  annotation_text=name,annotation_font_size=10,
  annotation_position="top left")
 fig.update_layout(height=620,template="plotly_dark",
 paper_bgcolor="#131722",plot_bgcolor="#131722",
 font=dict(color="#d1d4dc",size=11),
 margin=dict(l=5,r=65,t=10,b=5),showlegend=False,
 hovermode="x unified",dragmode="pan",
 xaxis_rangeslider_visible=False)
 fig.update_xaxes(gridcolor="#1e222d",zeroline=False,
 showspikes=True,spikemode="across",
 spikesnap="cursor",spikecolor="#787b86",
 tickformat="%H:%M",
 rangebreaks=[dict(bounds=["sat","mon"])])
 fig.update_yaxes(side="right",gridcolor="#1e222d",
 zeroline=False,showspikes=True,
 spikemode="across",spikesnap="cursor",
 spikecolor="#787b86")
 cfg={"scrollZoom":True,"displaylogo":False,
 "displayModeBar":False}
 st.plotly_chart(fig,use_container_width=True,config=cfg)
 st.subheader("Levels")
 rows=[]
 for x in sorted(valid,key=lambda z:z[1],reverse=True):
  rows.append([x[0],round(x[1],2),
  round((x[1]-price)/price*100,2)])
 st.dataframe(pd.DataFrame(rows,
 columns=["Level","Price","Dist %"]),
 use_container_width=True,hide_index=True)
 def scanOB(frame,label):
  out=[]
  v=frame.copy()
  v["Body"]=(v.Close-v.Open).abs()
  avg=v.Body.rolling(20).mean()
  avgV=v.Volume.rolling(20).mean()
  for i in range(22,len(v)):
   if v.index[i].date()!=today:
    continue
   p=v.iloc[i-1]
   c=v.iloc[i]
   if pd.isna(avg.iloc[i]) or pd.isna(avgV.iloc[i]):
    continue
   ratio=c.Volume/p.Volume if p.Volume else 0
   bull=(p.Close<p.Open and c.Close>c.Open and
   c.Body>avg.iloc[i]*1.5 and c.Close>p.High)
   bear=(p.Close>p.Open and c.Close<c.Open and
   c.Body>avg.iloc[i]*1.5 and c.Close<p.Low)
   if not bull and not bear:
    continue
   if ratio<=1 or c.Volume<=avgV.iloc[i]:
    continue
   prior=v.iloc[i-23:i-3]
   recent=v.iloc[i-4:i]
   sweep=False
   if bull:
    lev=float(prior.Low.min())
    if prevLow:
     lev=min(lev,prevLow)
    sweep=float(recent.Low.min())<lev and c.Close>lev
   if bear:
    lev=float(prior.High.max())
    if prevHigh:
     lev=max(lev,prevHigh)
    sweep=float(recent.High.max())>lev and c.Close<lev
   swing=v.iloc[i-11:i-1]
   mss=False
   if bull and c.Close>float(swing.High.max()):
    mss=True
   if bear and c.Close<float(swing.Low.min()):
    mss=True
   entry=(float(p.High)+float(p.Low))/2
   after=v.iloc[i+2:]
   touches=0
   if len(after):
    hit=(after.Low<=p.High)&(after.High>=p.Low)
    touches=int(hit.sum())
   direction="BULLISH" if bull else "BEARISH"
   score=0
   if sweep:
    score+=25
   if mss:
    score+=20
   score+=15 if ratio>=2 else 10 if ratio>=1.3 else 4
   score+=10 if touches==0 else 5 if touches==1 else -10
   if near(entry):
    score+=10
   if bias==direction:
    score+=10
   elif bias!="NEUTRAL":
    score-=10
   if bull:
    sl=float(p.Low)
    tg=[x for x in valid if x[1]>entry+abs(entry-sl)]
    tp=entry+2*abs(entry-sl)
    tpName="2R"
    if tg:
     t=min(tg,key=lambda z:z[1])
     tp,tpName=t[1],t[0]
    status="WAIT"
    if price<sl:
     status="MISSED"
    elif price<=entry:
     status="TAPPED"
   else:
    sl=float(p.High)
    tg=[x for x in valid if x[1]<entry-abs(sl-entry)]
    tp=entry-2*abs(sl-entry)
    tpName="2R"
    if tg:
     t=max(tg,key=lambda z:z[1])
     tp,tpName=t[1],t[0]
    status="WAIT"
    if price>sl:
     status="MISSED"
    elif price>=entry:
     status="TAPPED"
   rr=abs(tp-entry)/(abs(entry-sl) or 1)
   out.append([label,direction,status,
   v.index[i-1].strftime("%H:%M"),score,
   "SWEEP" if sweep else "NO SWEEP",
   "MSS" if mss else "NO MSS",round(float(ratio),2),
   touches,round(entry,2),round(sl,2),round(tp,2),
   tpName,round(rr,1)])
  return out
 rows=[]
 for t in ["M5","M15","H1"]:
  rows+=scanOB(data[t],t)
 rows=sorted(rows,key=lambda x:x[4],reverse=True)
 st.subheader("OB Scan")
 if rows:
  cols=["TF","Dir","Status","Time","Score","Sweep",
  "MSS","Ratio","Touch","Entry","SL","TP",
  "TP Type","RR"]
  st.dataframe(pd.DataFrame(rows[:10],columns=cols),
  use_container_width=True,hide_index=True)
  top=rows[0]
  if top[4]>=70 and top[5]=="SWEEP" and top[6]=="MSS":
   st.success("TRADE SETUP "+str(top))
 else:
  st.write("No OB today")
 st.subheader("Engulfing Retest")
 erows=[]
 zones=[]
 for i in range(max(1,len(h1)-72),len(h1)):
  for d in ["BEARISH","BULLISH"]:
   if isEngulf(h1.iloc[i-1],h1.iloc[i],d):
    zones.append([d,h1.index[i],
    float(h1.iloc[i].High),float(h1.iloc[i].Low)])
 m5=data["M5"]
 m1=data["M1"]
 for d,ztime,zhigh,zlow in zones:
  v=m5[(m5.index>ztime)]
  v=v[v.index.date==today]
  for i in range(1,len(v)):
   c=v.iloc[i]
   if not isEngulf(v.iloc[i-1],c,d):
    continue
   entry=(float(c.Open)+float(c.Close))/2
   if entry<zlow or entry>zhigh:
    continue
   mv=m1[m1.index<=v.index[i]].tail(45)
   mss=False
   for j in range(10,len(mv)):
    sw=mv.iloc[j-10:j]
    cl=float(mv.iloc[j].Close)
    if d=="BEARISH" and cl<float(sw.Low.min()):
     mss=True
    if d=="BULLISH" and cl>float(sw.High.max()):
     mss=True
   if not mss:
    continue
   score=70
   score+=15 if bias==d else -15 if bias!="NEUTRAL" else 0
   if near(entry):
    score+=10
   if d=="BEARISH":
    sl=float(c.High)
    tp=entry-3*(sl-entry)
    side="SELL"
    status="MISSED" if price>sl else "TAPPED" if price>=entry else "WAIT"
   else:
    sl=float(c.Low)
    tp=entry+3*(entry-sl)
    side="BUY"
    status="MISSED" if price<sl else "TAPPED" if price<=entry else "WAIT"
   erows.append([side,status,score,
   v.index[i].strftime("%H:%M"),round(entry,2),
   round(sl,2),round(tp,2),"1:3"])
 erows=sorted(erows,key=lambda x:x[2],reverse=True)
 if erows:
  cols=["Signal","Status","Score","M5 Time",
  "Entry","SL","TP","RR"]
  st.dataframe(pd.DataFrame(erows[:5],columns=cols),
  use_container_width=True,hide_index=True)
 else:
  st.write("No engulfing setup today")
live()