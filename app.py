import streamlit as st, requests, numpy as np, pandas as pd, json
import yfinance as yf
import streamlit.components.v1 as components

st.set_page_config(layout="wide", page_title="ABSORBED")
st.markdown("<style>.stApp{background:#000;color:#fff}header{display:none}</style>",unsafe_allow_html=True)

SYMBOLS={
 "US100 (OKX)":("okx","US100-USDT-SWAP"),"US30 (OKX)":("okx","US30-USDT-SWAP"),
 "GOLD-PAXG (Binance)":("binance","PAXGUSDT"),"BTCUSD (Binance)":("binance","BTCUSDT"),
 "ETHUSD (Binance)":("binance","ETHUSDT"),
 "US100 CME NQ (Yahoo)":("yahoo","NQ=F"),"GOLD CME GC (Yahoo)":("yahoo","GC=F"),
}
c1,c2,c3=st.columns([4,2,1])
symbol=c1.selectbox("Symbol",list(SYMBOLS))
tf=c2.selectbox("TF",["M1","M5","M15","H1"],index=1)
with c3:
    st.write("")
    with st.popover("⋮"):
        show_book=st.checkbox("📖 Order Book",value=True)
        st.markdown("**Show levels from:**")
        show_m1=st.checkbox("M1 levels",value=False)
        show_m5=st.checkbox("M5 levels",value=False)
        show_m15=st.checkbox("M15 levels",value=True)
        show_h1=st.checkbox("H1 levels",value=False)
        show_prev=st.checkbox("Previous Day 🎯",value=True)
        st.markdown("**Level types:**")
        show_hvn=st.checkbox("HVN",value=True); show_lvn=st.checkbox("LVN",value=True)
        show_poc=st.checkbox("POC",value=True); show_vah=st.checkbox("VAH",value=True); show_val=st.checkbox("VAL",value=True)

source,code=SYMBOLS[symbol]
BTF={"M1":"1m","M5":"5m","M15":"15m","H1":"1h"}; OTF=BTF
YTF={"M1":("1m","1d"),"M5":("5m","5d"),"M15":("15m","5d"),"H1":("60m","1mo")}

@st.cache_data(ttl=60,show_spinner=False)
def get_cached(source,code,t):
    if source=="binance":
        d=requests.get("https://data-api.binance.vision/api/v3/klines",params={"symbol":code,"interval":BTF[t],"limit":1000},timeout=10).json()
        df=pd.DataFrame(d,columns=["time","Open","High","Low","Close","Volume","ct","qv","tr","BuyVolume","bq","i"])
        df["time"]=pd.to_datetime(df["time"],unit="ms",utc=True); df=df.set_index("time").tz_convert("Africa/Johannesburg")
    elif source=="okx":
        d=requests.get("https://www.okx.com/api/v5/market/candles",params={"instId":code,"bar":OTF[t],"limit":"300"},timeout=10).json()["data"][::-1]
        df=pd.DataFrame(d,columns=["time","Open","High","Low","Close","Volume","a","b","c"])
        df["time"]=pd.to_datetime(df["time"].astype(float),unit="ms",utc=True); df=df.set_index("time").tz_convert("Africa/Johannesburg")
        df["BuyVolume"]=df["Volume"].astype(float)/2
    else:
        df=yf.download(code,interval=YTF[t][0],period=YTF[t][1],progress=False,auto_adjust=True)
        if isinstance(df.columns,pd.MultiIndex): df.columns=df.columns.get_level_values(0)
        df=df.dropna()
        if df.index.tz is None: df.index=df.index.tz_localize("UTC")
        df.index=df.index.tz_convert("Africa/Johannesburg"); df["BuyVolume"]=df["Volume"]/2
    for col in ["Open","High","Low","Close","Volume","BuyVolume"]: df[col]=df[col].astype(float)
    df["SellVolume"]=df["Volume"]-df["BuyVolume"]
    return df
def get(t): return get_cached(source,code,t)

def make_levels(df,label,bins=60):
    hist,edges=np.histogram(df["Close"],bins=bins,weights=df["Volume"])
    buy,_=np.histogram(df["Close"],bins=bins,weights=df["BuyVolume"])
    centers=(edges[:-1]+edges[1:])/2; poc=int(np.argmax(hist)); lo=hi=poc; vol=hist[poc]
    while vol<hist.sum()*0.70 and (lo>0 or hi<bins-1):
        if (hist[hi+1] if hi<bins-1 else -1)>=(hist[lo-1] if lo>0 else -1): hi+=1; vol+=hist[hi]
        else: lo-=1; vol+=hist[lo]
    def info(i,typ):
        sub=df[(df.Close>=edges[i])&(df.Close<=edges[i+1])]
        if sub.empty: return None
        return {"type":f"{label} {typ}","price":float(centers[i]),"low":float(edges[i]),"high":float(edges[i+1]),
                "vol":float(hist[i]),"buy%":float(buy[i]/hist[i]*100 if hist[i] else 50),
                "start":sub.index[0],"peak":sub.Volume.idxmax()}
    levels=[info(poc,"POC"),info(hi,"VAH"),info(lo,"VAL")]
    for i in range(1,bins-1):
        if hist[i]>hist[i-1] and hist[i]>hist[i+1] and hist[i]>hist.mean(): levels.append(info(i,"HVN"))
        if hist[i]<hist[i-1] and hist[i]<hist[i+1] and hist[i]<hist.mean()*0.7: levels.append(info(i,"LVN"))
    keep=[l for l in levels if l and any(x in l["type"] for x in ["POC","VAH","VAL"])]
    keep+=sorted([l for l in levels if l and "HVN" in l["type"]],key=lambda x:x["vol"],reverse=True)[:3]
    keep+=sorted([l for l in levels if l and "LVN" in l["type"]],key=lambda x:x["vol"])[:3]
    return keep

df=get(tf); d15=get("M15"); price=float(df.Close.iloc[-1])
levels=[]
for label,show in {"M1":show_m1,"M5":show_m5,"M15":show_m15,"H1":show_h1}.items():
    if show:
        try: levels+=make_levels(get(label),label)
        except: pass
if show_prev:
    try:
        days=sorted(set(d15.index.date))
        if len(days)>=2:
            yday=d15[d15.index.date==days[-2]]; today=d15[d15.index.date==days[-1]]
            for l in make_levels(yday,"PrevDay"):
                touched=((today.Low<=l["price"])&(today.High>=l["price"])).any() if not today.empty else False
                l["type"]+=" 🎯NAKED" if not touched else " (filled)"
                if not touched: levels.append(l)
    except: pass
if not levels: levels=make_levels(d15,"M15")
type_map={"HVN":show_hvn,"LVN":show_lvn,"POC":show_poc,"VAH":show_vah,"VAL":show_val}
levels=[l for l in levels if any(k in l["type"] and v for k,v in type_map.items())]
for l in levels:
    l["dist"]=price-l["price"]; recent=d15.Close.tail(3)
    broken=(l["price"]<price and (recent<l["low"]).all()) or (l["price"]>price and (recent>l["high"]).all())
    l["valid"]=not broken and abs(l["dist"])/price<0.03
valid=[l for l in levels if l["valid"]]
above=sorted([l for l in valid if l["price"]>price],key=lambda x:x["price"])
below=sorted([l for l in valid if l["price"]<price],key=lambda x:x["price"],reverse=True)
next_up=above[0] if above else None; next_down=below[0] if below else None
bias="NEUTRAL ⚪"
tp=[l for l in valid if "POC" in l["type"]]
if tp: bias="BULLISH 🟢" if price>min(tp,key=lambda x:abs(x["dist"]))["price"] else "BEARISH 🔴"
st.markdown(f"## {symbol} {price:,.2f} | Bias: {bias}")
if next_up and next_down:
    if "BULLISH" in bias: st.success(f"🎯 SIGNAL: UP to {next_up['type']} {next_up['price']:,.2f} ({abs(next_up['dist']):.0f} pts) | Invalid below {next_down['price']:,.2f}")
    elif "BEARISH" in bias: st.error(f"🎯 SIGNAL: DOWN to {next_down['type']} {next_down['price']:,.2f} ({abs(next_down['dist']):.0f} pts) | Invalid above {next_up['price']:,.2f}")
    st.info(f"🟢 LONG {next_down['price']:,.2f} SL {next_down['low']:,.2f} TP {next_up['price']:,.2f} | 🔴 SHORT {next_up['price']:,.2f} SL {next_up['high']:,.2f} TP {next_down['price']:,.2f}")

view=df.tail(200)
candles=[{"time":int(t.timestamp()),"open":float(r.Open),"high":float(r.High),"low":float(r.Low),"close":float(r.Close)} for t,r in view.iterrows()]
volumes=[{"time":int(t.timestamp()),"value":float(r.Volume),"color":"#00c896" if r.Close>=r.Open else "#ff2e4d"} for t,r in view.iterrows()]
COLORS={"POC":"#ff2e4d","VAH":"#4d7cff","VAL":"#4d7cff","HVN":"#ffb300","LVN":"#ff4dff"}
lines=[]
for l in valid:
    col=next((v for k,v in COLORS.items() if k in l["type"]),"#888")
    lines.append({"price":l["price"],"color":col,"title":f"{l['type']} {l['price']:.0f} | {l['vol']:.0f} | {l['buy%']:.0f}%"})
markers=[]; max_t=view.Volume.idxmax(); mc=view.loc[max_t]
side="SOLD" if mc.SellVolume>mc.BuyVolume else "BOUGHT"
if source!="binance": side=""
markers.append({"time":int(max_t.timestamp()),"position":"aboveBar","color":"#ffd700","shape":"arrowDown","text":f"★ MAX {mc.Volume:.0f} {side}"})
for t,r in view[view.Volume>=view.Volume.quantile(0.90)].iterrows():
    sold=r.SellVolume>r.BuyVolume
    markers.append({"time":int(t.timestamp()),"position":"belowBar" if sold else "aboveBar","color":"#ff2e4d" if sold else "#00c896","shape":"circle","text":str(int((r.SellVolume if sold else r.BuyVolume)/(10 if r.Volume>999 else 1)))})
markers=sorted(markers,key=lambda x:x["time"])

live_source,live_code=source,code
if symbol=="US100 CME NQ (Yahoo)": live_source,live_code="okx","US100-USDT-SWAP"
if symbol=="GOLD CME GC (Yahoo)": live_source,live_code="binance","PAXGUSDT"
# Bucket size like video: Gold $1, US100 5pts, BTC $10
bucket=1 if "GOLD" in symbol or "ETH" in symbol else 5 if "US" in symbol else 10
book_display="flex" if show_book else "none"
chart_width="62%" if show_book else "100%"

html=f"""
<style>
body{{margin:0;background:#000;color:#fff;font-family:Arial}}
#wrap{{display:flex;gap:6px}} #chart{{width:{chart_width};height:650px}}
#book{{display:{book_display};flex-direction:column;width:38%;height:650px;background:#0a0a0a;border:1px solid #222}}
#book h3{{margin:6px;text-align:center;font-size:14px}} #wall{{text-align:center;font-size:12px;padding:4px;background:#111}}
table{{width:100%;border-collapse:collapse;font-size:13px}} td,th{{padding:5px;text-align:center}}
.bid{{color:#00c896}} .ask{{color:#ff2e4d}} .mid{{background:#222;font-weight:bold}}
.bigAsk{{background:#ff2e4d;color:#fff;font-weight:bold}} .bigBid{{background:#00c896;color:#000;font-weight:bold}}
</style>
<div id="wrap"><div id="chart"></div>
<div id="book"><h3>📖 ORDER BOOK • LIVE</h3><div id="wall">Loading wall...</div>
<table><thead><tr><th class="bid">BID</th><th>PRICE</th><th class="ask">ASK</th></tr></thead><tbody id="rows"></tbody></table></div></div>
<script src="https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js"></script>
<script>
const chart=LightweightCharts.createChart(document.getElementById('chart'),{{layout:{{background:{{color:'#000'}},textColor:'#ccc'}},grid:{{vertLines:{{color:'#111'}},horzLines:{{color:'#111'}}}},timeScale:{{timeVisible:true}}}});
const series=chart.addCandlestickSeries({{upColor:'#00c896',downColor:'#ff2e4d',borderVisible:false,wickUpColor:'#00c896',wickDownColor:'#ff2e4d'}});
const vol=chart.addHistogramSeries({{priceFormat:{{type:'volume'}},priceScaleId:''}});
chart.priceScale('').applyOptions({{scaleMargins:{{top:0.85,bottom:0}}}});
series.setData({json.dumps(candles)}); vol.setData({json.dumps(volumes)}); series.setMarkers({json.dumps(markers)});
{json.dumps(lines)}.forEach(l=>series.createPriceLine({{price:l.price,color:l.color,lineWidth:2,axisLabelVisible:true,title:l.title}}));
chart.timeScale().fitContent();

async function updateCandle(){{
 try{{let c=null;
  if("{live_source}"==="binance"){{let d=await (await fetch("https://data-api.binance.vision/api/v3/klines?symbol={live_code}&interval={BTF[tf]}&limit=2")).json();let k=d[d.length-1];c={{time:k[0]/1000,open:+k[1],high:+k[2],low:+k[3],close:+k[4],vol:+k[5]}};}}
  else if("{live_source}"==="okx"){{let d=(await (await fetch("https://www.okx.com/api/v5/market/candles?instId={live_code}&bar={OTF[tf]}&limit=2")).json()).data[0];c={{time:+d[0]/1000,open:+d[1],high:+d[2],low:+d[3],close:+d[4],vol:+d[5]}};}}
  if(c){{series.update(c);vol.update({{time:c.time,value:c.vol,color:c.close>=c.open?'#00c896':'#ff2e4d'}});}}
 }}catch(e){{}}
}}
let prevWall=null;
async function updateBook(){{
 if("{book_display}"==="none") return;
 try{{let bids=[],asks=[];
  if("{live_source}"==="binance"){{let d=await (await fetch("https://data-api.binance.vision/api/v3/depth?symbol={live_code}&limit=100")).json();bids=d.bids;asks=d.asks;}}
  else{{let d=(await (await fetch("https://www.okx.com/api/v5/market/books?instId={live_code}&sz=100")).json()).data[0];bids=d.bids;asks=d.asks;}}
  let B={{}},A={{}},bucket={bucket};
  bids.forEach(x=>{{let p=Math.floor(+x[0]/bucket)*bucket;B[p]=(B[p]||0)+(+x[1]);}});
  asks.forEach(x=>{{let p=Math.ceil(+x[0]/bucket)*bucket;A[p]=(A[p]||0)+(+x[1]);}});
  let mid=(+bids[0][0]+ +asks[0][0])/2;
  let prices=[]; for(let i=7;i>=-7;i--) prices.push(Math.round(mid/bucket)*bucket+i*bucket);
  let maxBid=Math.max(...Object.values(B),0), maxAsk=Math.max(...Object.values(A),0);
  let wallBid=Object.keys(B).find(k=>B[k]===maxBid), wallAsk=Object.keys(A).find(k=>A[k]===maxAsk);
  let wallText = maxAsk>maxBid ? `🔴 Biggest SELL wall: ${{maxAsk.toFixed(1)}} at ${{wallAsk}}` : `🟢 Biggest BUY wall: ${{maxBid.toFixed(1)}} at ${{wallBid}}`;
  if(prevWall && prevWall!==wallText) wallText+=" ⚠️ WALL MOVED/GONE?";
  prevWall=wallText; document.getElementById('wall').innerText=wallText;
  document.getElementById('rows').innerHTML=prices.map(p=>{{
    let b=B[p]||B[p.toFixed(0)]||0, a=A[p]||A[p.toFixed(0)]||0;
    // find close keys
    Object.keys(B).forEach(k=>{{if(+k===p)b=B[k]}}); Object.keys(A).forEach(k=>{{if(+k===p)a=A[k]}});
    let isMid=Math.abs(p-mid)<bucket;
    return `<tr><td class="${{b===maxBid&&b>0?'bigBid':'bid'}}">${{b?b.toFixed(1):''}}</td><td class="${{isMid?'mid':''}}">${{p.toLocaleString()}}</td><td class="${{a===maxAsk&&a>0?'bigAsk':'ask'}}">${{a?a.toFixed(1):''}}</td></tr>`;
  }}).join('');
 }}catch(e){{document.getElementById('wall').innerText='Order book loading...';}}
}}
setInterval(updateCandle,2000); setInterval(updateBook,1000); updateCandle(); updateBook();
</script>
"""
components.html(html,height=670)
st.caption("📖 Left BID = buy orders waiting below | Right ASK = sell orders waiting above | Biggest highlighted = wall like 900 in video. Watch: does wall stay (tika) or disappear (hata/spoof)?")
st.subheader("Levels Table")
rows=[[l["type"],round(l["price"],2),round(l["dist"],2),round(l["vol"],2),f"{l['buy%']:.0f}%",l["start"].strftime("%d %b %H:%M"),l["peak"].strftime("%d %b %H:%M"),"VALID ✅" if l["valid"] else "INVALID ❌"] for l in sorted(levels,key=lambda x:abs(x["dist"]))]
st.dataframe(pd.DataFrame(rows,columns=["Level","Price","Distance","Volume","Buy %","Started","Peak Candle","Status"]),use_container_width=True)