import streamlit as st
import yfinance as yf
import plotly.graph_objects as go
import numpy as np
import pandas as pd

try:
    from streamlit_autorefresh import st_autorefresh
    st_autorefresh(interval=60_000, key="refresh")  # 11. Auto-refresh 60s
except:
    pass

st.set_page_config(page_title="Volume Profile", layout="wide")
st.title("📊 Volume Profile Pro")

SYMBOLS = {"XAUUSD":"GC=F","BTCUSD":"BTC-USD","EURUSD":"EURUSD=X","GBPUSD":"GBPUSD=X","US30":"^DJI","NAS100":"^NDX"}
TF = {"M1":("1m","1d","cyan"),"M5":("5m","5d","purple"),"M15":("15m","5d","orange"),"H1":("60m","1mo","red")}

symbol = st.selectbox("Symbol", list(SYMBOLS.keys()))
chart_tf = st.selectbox("Chart Timeframe", list(TF.keys()), index=1)
show = st.multiselect("Show POCs", list(TF.keys()), default=list(TF.keys()))
show_hvn_lvn = st.checkbox("Show HVN / LVN", value=True)

def get_data(tf):
    interval, period, _ = TF[tf]
    df = yf.download(SYMBOLS[symbol], interval=interval, period=period, progress=False, auto_adjust=True)
    if df.empty: return df
    if isinstance(df.columns, pd.MultiIndex): df.columns = df.columns.get_level_values(0)
    df = df.dropna()
    if df.index.tz is None: df.index = df.index.tz_localize("UTC")
    df.index = df.index.tz_convert("Africa/Johannesburg")
    return df

def profile(df, bins=50):
    if df.empty or df["Volume"].sum()==0: return None
    prices, vols = df["Close"].values, df["Volume"].values
    hist, edges = np.histogram(prices, bins=bins, weights=vols)
    centers = (edges[:-1]+edges[1:])/2
    poc_i = int(np.argmax(hist))

    # 1. Value Area 70%
    total, va_vol, lo, hi = hist.sum(), hist[poc_i], poc_i, poc_i
    while va_vol < total*0.70 and (lo>0 or hi<bins-1):
        up = hist[hi+1] if hi<bins-1 else -1
        down = hist[lo-1] if lo>0 else -1
        if up >= down: hi+=1; va_vol+=hist[hi]
        else: lo-=1; va_vol+=hist[lo]
    vah, val = centers[hi], centers[lo]

    hvn, lvn = [], []
    for i in range(1,bins-1):
        if hist[i]>hist[i-1] and hist[i]>hist[i+1] and hist[i]>hist.mean(): hvn.append(i)
        if hist[i]<hist[i-1] and hist[i]<hist[i+1] and hist[i]<hist.mean()*0.7: lvn.append(i)
    hvn = sorted(hvn, key=lambda i: hist[i], reverse=True)[:3]
    lvn = sorted(lvn, key=lambda i: hist[i])[:3]

    def info(i):
        mask = (prices>=edges[i]) & (prices<=edges[i+1])
        sub = df[mask]
        if sub.empty: return centers[i], hist[i], "-", "-"
        return centers[i], hist[i], sub.index[0].strftime("%d %b %H:%M"), sub["Volume"].idxmax().strftime("%d %b %H:%M")

    return {"poc":info(poc_i),"vah":vah,"val":val,
            "hvn":[info(i) for i in hvn],"lvn":[info(i) for i in lvn]}

df = get_data(chart_tf)
if df.empty:
    st.error("No data. Market closed? Try BTCUSD."); st.stop()

current = float(df["Close"].iloc[-1])
profiles = {}
for tf in show:
    p = profile(get_data(tf))
    if p: profiles[tf]=p

# 4. Auto Bias using H1
bias, reason = "NEUTRAL ⚪", "Price inside Value Area"
if "H1" in profiles:
    h1 = profiles["H1"]
    if current > h1["vah"]: bias, reason = "BULLISH 🟢", "Price above H1 Value Area + POC"
    elif current < h1["val"]: bias, reason = "BEARISH 🔴", "Price below H1 Value Area + POC"
    elif current > h1["poc"][0]: bias, reason = "LEAN BULLISH 🟢", "Above H1 POC, inside Value Area"
    else: bias, reason = "LEAN BEARISH 🔴", "Below H1 POC, inside Value Area"

c1,c2,c3 = st.columns(3)
c1.metric(symbol, f"{current:.2f}")
c2.metric("Auto Bias", bias)
c3.metric("Reason", reason)

# 7. Confluence: POCs close together
poc_prices = [(tf,p["poc"][0]) for tf,p in profiles.items()]
tol = current*0.0015  # 0.15%
strong = []
for tf,price in poc_prices:
    group = [t for t,pr in poc_prices if abs(pr-price)<=tol]
    if len(group)>=2 and group not in strong: strong.append(group)
for g in strong:
    lvl = np.mean([pr for t,pr in poc_prices if t in g])
    st.success(f"🔥 STRONG CONFLUENCE {len(g)}/{len(poc_prices)}: {' + '.join(g)} POC at {lvl:.2f}")

# 2. Naked POC (yesterday)
try:
    d15 = get_data("M15")
    days = sorted(set(d15.index.date))
    if len(days)>=2:
        yday = d15[d15.index.date==days[-2]]
        today = d15[d15.index.date==days[-1]]
        yp = profile(yday)
        if yp:
            npoc = yp["poc"][0]
            touched = ((today["Low"]<=npoc)&(today["High"]>=npoc)).any() if not today.empty else False
            status = "✅ Filled/touched today" if touched else "🎯 NAKED - not touched yet, magnet target"
            st.warning(f"Yesterday POC: {npoc:.2f} | {status} | Distance: {abs(current-npoc):.2f}")
            naked_poc = npoc
        else: naked_poc=None
    else: naked_poc=None
except: naked_poc=None

# Chart
fig = go.Figure(data=[go.Candlestick(x=df.index,open=df["Open"],high=df["High"],low=df["Low"],close=df["Close"],name=symbol)])

# Value Area shading for chart TF
if chart_tf in profiles:
    p=profiles[chart_tf]
    fig.add_hrect(y0=p["val"],y1=p["vah"],fillcolor="blue",opacity=0.08,line_width=0,
                  annotation_text=f"Value Area {p['val']:.2f}-{p['vah']:.2f}")
    fig.add_hline(y=p["vah"],line_color="blue",line_dash="dash",annotation_text=f"VAH {p['vah']:.2f}")
    fig.add_hline(y=p["val"],line_color="blue",line_dash="dash",annotation_text=f"VAL {p['val']:.2f}")

if naked_poc:
    fig.add_hline(y=naked_poc,line_color="gold",line_width=3,line_dash="dashdot",
                  annotation_text=f"NAKED POC {naked_poc:.2f}")

# Max volume candle
max_idx=df["Volume"].idxmax(); mc=df.loc[max_idx]
fig.add_trace(go.Scatter(x=[max_idx],y=[mc["High"]*1.001],mode="markers+text",text=["★ MAX VOL"],
    textposition="top center",marker=dict(size=18,color="gold",symbol="star",line=dict(color="black",width=1))))
fig.add_annotation(x=max_idx,y=mc["High"],text=f"{int(mc['Volume']):,} contracts<br>{max_idx.strftime('%d %b %H:%M')} SAST",
    showarrow=True,arrowhead=2,bgcolor="gold",font=dict(color="black"))

rows=[]
for tf,p in profiles.items():
    price,vol,start,peak=p["poc"]
    fig.add_hline(y=price,line_color=TF[tf][2],line_width=2,
                  annotation_text=f"{tf} POC {price:.2f} | {peak}",annotation_position="right")
    # 5. Distance
    rows.append([tf,"POC",round(price,2),round(current-price,2),int(vol),start,peak])
    rows.append([tf,"VAH",round(p["vah"],2),round(current-p["vah"],2),"-","-","-"])
    rows.append([tf,"VAL",round(p["val"],2),round(current-p["val"],2),"-","-","-"])
    for price,vol,start,peak in p["hvn"]:
        if show_hvn_lvn and tf==chart_tf:
            fig.add_hline(y=price,line_color="green",line_dash="dash",annotation_text=f"HVN {price:.2f} | {peak}",annotation_position="left")
        rows.append([tf,"HVN",round(price,2),round(current-price,2),int(vol),start,peak])
    for price,vol,start,peak in p["lvn"]:
        if show_hvn_lvn and tf==chart_tf:
            fig.add_hline(y=price,line_color="red",line_dash="dot",annotation_text=f"LVN {price:.2f} | {peak}",annotation_position="left")
        rows.append([tf,"LVN",round(price,2),round(current-price,2),int(vol),start,peak])

fig.update_layout(height=650,xaxis_rangeslider_visible=False,title=f"{symbol} {chart_tf} | {bias}")
st.plotly_chart(fig,use_container_width=True)

st.subheader("🕐 Levels, Distance & Times (SAST)")
st.caption("Distance + = price above level | Distance - = price below level")
st.dataframe(pd.DataFrame(rows,columns=["TF","Type","Price","Distance","Contracts","Started","Peak Candle"]),use_container_width=True)
st.info(f"★ Biggest {chart_tf} candle: {max_idx.strftime('%d %b %H:%M')} SAST | {int(mc['Volume']):,} contracts | Close {mc['Close']:.2f} | Auto-refresh: 60s")