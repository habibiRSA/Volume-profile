import streamlit as st, requests, numpy as np, pandas as pd, datetime
import yfinance as yf
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit.components.v1 as components

st.set_page_config(layout="wide", page_title="ABSORBED")
st.markdown("<style>.stApp{background:#000;color:#fff}header{display:none}</style>",unsafe_allow_html=True)

live = st.toggle("🔴 LIVE 5s refresh", value=True)
try:
    from streamlit_autorefresh import st_autorefresh
    if live:
        st_autorefresh(interval=5_000, key="r")
except: pass

SYMBOLS={
 "US100 (OKX)":("okx","US100-USDT-SWAP"),"US100 CME NQ (Yahoo)":("yahoo","NQ=F"),
 "US30 (OKX)":("okx","US30-USDT-SWAP"),"US30 CME YM (Yahoo)":("yahoo","YM=F"),
 "GOLD-PAXG (Binance)":("binance","PAXGUSDT"),"GOLD CME GC (Yahoo)":("yahoo","GC=F"),
 "BTCUSD (Binance)":("binance","BTCUSDT"),"ETHUSD (Binance)":("binance","ETHUSDT"),
}
TV={
 "US100 (OKX)":"CAPITALCOM:US100","US100 CME NQ (Yahoo)":"CME_MINI:NQ1!",
 "US30 (OKX)":"CAPITALCOM:US30","US30 CME YM (Yahoo)":"CBOT_MINI:YM1!",
 "GOLD-PAXG (Binance)":"OANDA:XAUUSD","GOLD CME GC (Yahoo)":"COMEX:GC1!",
 "BTCUSD (Binance)":"BINANCE:BTCUSDT","ETHUSD (Binance)":"BINANCE:ETHUSDT",
}
c1,c2=st.columns(2)
symbol=c1.selectbox("Symbol",list(SYMBOLS)); tf=c2.selectbox("TF",["M1","M5","M15","H1"],index=1)
source,code=SYMBOLS[symbol]
BTF={"M1":"1m","M5":"5m","M15":"15m","H1":"1h"}; OTF=BTF
YTF={"M1":("1m","1d"),"M5":("5m","5d"),"M15":("15m","5d"),"H1":("60m","1mo")}

def get(t):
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

def make_levels(df,label,bins=60):
    hist,edges=np.histogram(df["Close"],bins=bins,weights=df["Volume"])
    buy,_=np.histogram(df["Close"],bins=bins,weights=df["BuyVolume"])
    centers=(edges[:-1]+edges[1:])/2; poc=int(np.argmax(hist))
    lo=hi=poc; vol=hist[poc]
    while vol<hist.sum()*0.70 and (lo>0 or hi<bins-1):
        if (hist[hi+1] if hi<bins-1 else -1)>=(hist[lo-1] if lo>0 else -1): hi+=1; vol+=hist[hi]
        else: lo-=1; vol+=hist[lo]
    def info(i,typ):
        sub=df[(df.Close>=edges[i])&(df.Close<=edges[i+1])]
        if sub.empty: return None
        return {"type":f"{label} {typ}","price":centers[i],"low":edges[i],"high":edges[i+1],
                "vol":hist[i],"buy%":buy[i]/hist[i]*100 if hist[i] else 50,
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
st.caption(f"🔴 LIVE | Last candle: {df.index[-1].strftime('%H:%M:%S')} SAST | Updated: {datetime.datetime.now().strftime('%H:%M:%S')} | Price {price:,.2f}")

levels=make_levels(d15,"Today")
try:
    days=sorted(set(d15.index.date))
    if len(days)>=2:
        yday=d15[d15.index.date==days[-2]]; today=d15[d15.index.date==days[-1]]
        for l in make_levels(yday,"PrevDay"):
            touched=((today.Low<=l["price"])&(today.High>=l["price"])).any() if not today.empty else False
            l["type"]+= " 🎯NAKED" if not touched else " (filled)"
            if not touched: levels.append(l)
except: pass

for l in levels:
    l["dist"]=price-l["price"]
    recent=d15.Close.tail(3)
    broken=(l["price"]<price and (recent<l["low"]).all()) or (l["price"]>price and (recent>l["high"]).all())
    l["valid"]=not broken and abs(l["dist"])/price<0.03
valid=[l for l in levels if l["valid"]]
above=sorted([l for l in valid if l["price"]>price],key=lambda x:x["price"])
below=sorted([l for l in valid if l["price"]<price],key=lambda x:x["price"],reverse=True)
next_up=above[0] if above else None; next_down=below[0] if below else None

bias="NEUTRAL ⚪"
today_poc=[l for l in valid if l["type"]=="Today POC"]
if today_poc:
    bias="BULLISH 🟢" if price>today_poc[0]["price"] else "BEARISH 🔴"
    if next_up and "NAKED" in next_up["type"]: bias+=" | Magnet above"
    if next_down and "NAKED" in next_down["type"]: bias+=" | Magnet below"

st.markdown(f"## {symbol} {price:,.2f} | Bias: {bias}")
if next_up and next_down:
    if "BULLISH" in bias:
        st.success(f"🎯 SIGNAL: Price likely UP to {next_up['type']} {next_up['price']:,.2f} ({abs(next_up['dist']):.0f} pts) | Invalidation: close below {next_down['price']:,.2f}")
    elif "BEARISH" in bias:
        st.error(f"🎯 SIGNAL: Price likely DOWN to {next_down['type']} {next_down['price']:,.2f} ({abs(next_down['dist']):.0f} pts) | Invalidation: close above {next_up['price']:,.2f}")
    else:
        st.warning(f"🎯 RANGE: {next_down['type']} {next_down['price']:,.2f} -> {next_up['type']} {next_up['price']:,.2f}")
    st.info(f"🟢 LONG: Buy {next_down['type']} {next_down['price']:,.2f}, SL behind {next_down['low']:,.2f}, TP {next_up['price']:,.2f} | "
            f"🔴 SHORT: Sell {next_up['type']} {next_up['price']:,.2f}, SL behind {next_up['high']:,.2f}, TP {next_down['price']:,.2f}")

view=df.tail(70)
fig=make_subplots(rows=2,cols=1,shared_xaxes=True,row_heights=[0.85,0.15],vertical_spacing=0.02)
fig.add_trace(go.Candlestick(x=view.index,open=view.Open,high=view.High,low=view.Low,close=view.Close,
    increasing_line_color="#00c896",increasing_fillcolor="#00c896",
    decreasing_line_color="#ff2e4d",decreasing_fillcolor="#ff2e4d",name=""),row=1,col=1)

COLORS={"POC":"#ff2e4d","VAH":"#4d7cff","VAL":"#4d7cff","HVN":"#ffb300","LVN":"#ff4dff"}
for l in valid:
    col=next((v for k,v in COLORS.items() if k in l["type"]),"#888")
    x0=max(l["start"],view.index[0])
    if "LVN" in l["type"]:
        fig.add_shape(type="rect",x0=x0,x1=view.index[-1],y0=l["low"],y1=l["high"],fillcolor=col,opacity=0.15,line_color=col,row=1,col=1)
    else:
        fig.add_shape(type="line",x0=x0,x1=view.index[-1],y0=l["price"],y1=l["price"],
            line=dict(color=col,width=3 if "HVN" in l["type"] or "POC" in l["type"] else 1.5,
                      dash="dash" if "PrevDay" in l["type"] else "solid"),row=1,col=1)
    fig.add_annotation(x=view.index[-1],y=l["price"],text=f"{l['type']} {l['price']:,.0f} | {l['vol']:.0f} | {l['buy%']:.0f}%",
        showarrow=False,xanchor="left",font=dict(size=9,color=col),row=1,col=1)

bub=view[view.Volume>=view.Volume.quantile(0.85)]
for t,row in bub.iterrows():
    sold=row.SellVolume>row.BuyVolume
    label=int(row.SellVolume if sold else row.BuyVolume)
    if label>999: label=int(label/10)
    fig.add_trace(go.Scatter(x=[t],y=[row.Low if sold else row.High],mode="markers+text",text=[str(label)],
        textfont=dict(size=9,color="white"),marker=dict(size=32,
        color="rgba(255,46,77,0.25)" if sold else "rgba(0,200,150,0.25)",
        line=dict(color="#ff2e4d" if sold else "#00c896")),showlegend=False),row=1,col=1)

max_t=view.Volume.idxmax(); mc=view.loc[max_t]
side="SOLD 🔴" if mc.SellVolume>mc.BuyVolume else "BOUGHT 🟢"
if source!="binance": side="BOUGHT/SOLD n/a"
fig.add_trace(go.Scatter(x=[max_t],y=[mc.High],mode="markers+text",text=[f"★ MAX {mc.Volume:.0f} {side}"],
    textposition="top center",textfont=dict(color="gold",size=11),
    marker=dict(size=20,color="gold",symbol="star",line=dict(color="black"))),row=1,col=1)

colors=["#00c896" if c>=o else "#ff2e4d" for o,c in zip(view.Open,view.Close)]
fig.add_trace(go.Bar(x=view.index,y=view.Volume,marker_color=colors),row=2,col=1)
fig.update_layout(height=780,plot_bgcolor="#000",paper_bgcolor="#000",font_color="#ccc",
    xaxis_rangeslider_visible=False,showlegend=False,margin=dict(l=5,r=150,t=20,b=5))
fig.update_yaxes(side="right",gridcolor="#111"); fig.update_xaxes(gridcolor="#111")
st.plotly_chart(fig,use_container_width=True)
st.caption(f"★ Biggest candle: {max_t.strftime('%d %b %H:%M')} SAST | Volume {mc.Volume:.2f} | {side} | Buy {mc.BuyVolume:.2f} Sell {mc.SellVolume:.2f}")

# Real live TradingView chart
tv_tf={"M1":"1","M5":"5","M15":"15","H1":"60"}[tf]
st.subheader("🔴 Real Live Chart (TradingView)")
components.html(f'''
<div id="tv"></div>
<script src="https://s3.tradingview.com/tv.js"></script>
<script>
new TradingView.widget({{
  "container_id":"tv","width":"100%","height":520,
  "symbol":"{TV[symbol]}","interval":"{tv_tf}",
  "timezone":"Africa/Johannesburg","theme":"dark","style":"1","locale":"en"
}});
</script>
''',height=540)

st.subheader("Levels Table")
rows=[[l["type"],round(l["price"],2),round(l["dist"],2),round(l["vol"],2),f"{l['buy%']:.0f}%",
       l["start"].strftime("%d %b %H:%M"),l["peak"].strftime("%d %b %H:%M"),
       "VALID ✅" if l["valid"] else "INVALID ❌"] for l in sorted(levels,key=lambda x:abs(x["dist"]))]
st.dataframe(pd.DataFrame(rows,columns=["Level","Price","Distance","Volume","Buy %","Started","Peak Candle","Status"]),use_container_width=True)