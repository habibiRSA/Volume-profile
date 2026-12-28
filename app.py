import streamlit as st
import streamlit.components.v1 as components
import requests
import pandas as pd
import numpy as np
import json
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
@st.cache_data(ttl=5,show_spinner=False)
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
def chartHTML(inst,bar,levels):
 lv=json.dumps(levels)
 html="""
<div id="c" style="height:620px;background:#131722"></div>
<script src="https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
<script>
const el=document.getElementById('c');
const chart=LightweightCharts.createChart(el,{
width:el.clientWidth,height:620,
layout:{background:{color:'#131722'},
textColor:'#d1d4dc'},
grid:{vertLines:{color:'#1e222d'},
horzLines:{color:'#1e222d'}},
rightPriceScale:{borderColor:'#2a2e39'},
timeScale:{borderColor:'#2a2e39',timeVisible:true,
secondsVisible:false},
crosshair:{mode:0}});
const s=chart.addCandlestickSeries({
upColor:'#089981',downColor:'#f23645',
borderUpColor:'#089981',borderDownColor:'#f23645',
wickUpColor:'#089981',wickDownColor:'#f23645'});
const v=chart.addHistogramSeries({
priceFormat:{type:'volume'},priceScaleId:'vol'});
chart.priceScale('vol').applyOptions({
scaleMargins:{top:.85,bottom:0}});
const levels=__LEVELS__;
levels.forEach(function(x){
s.createPriceLine({price:x[1],color:x[2],lineWidth:1,
lineStyle:2,axisLabelVisible:true,title:x[0]});});
let first=true;
async function load(){
try{
let u='https://www.okx.com/api/v5/market/candles?instId=__INST__&bar=__BAR__&limit=300';
let r=await fetch(u);
let j=await r.json();
let rows=j.data.reverse();
let candles=rows.map(function(x){return{
time:Math.floor(x[0]/1000)+7200,
open:+x[1],high:+x[2],low:+x[3],close:+x[4]};});
let vols=rows.map(function(x){return{
time:Math.floor(x[0]/1000)+7200,value:+x[5],
color:+x[4]>=+x[1]?'rgba(8,153,129,.45)':
'rgba(242,54,69,.45)'};});
if(first){s.setData(candles);v.setData(vols);
chart.timeScale().fitContent();first=false;}
else{s.update(candles[candles.length-1]);
v.update(vols[vols.length-1]);}
}catch(e){}}
load();
setInterval(load,1000);
window.addEventListener('resize',function(){
chart.applyOptions({width:el.clientWidth});});
</script>
"""
 html=html.replace("__INST__",inst)
 html=html.replace("__BAR__",bar)
 html=html.replace("__LEVELS__",lv)
 return html
try:
 data={}
 for t in TF:
  data[t]=getData(code,t)
except Exception as e:
 st.error(str(e))
 st.stop()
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
 for name,