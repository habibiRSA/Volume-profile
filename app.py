import streamlit as st
import yfinance as yf
import plotly.graph_objects as go
import numpy as np
import pandas as pd

st.set_page_config(page_title="Volume Profile", layout="wide")
st.title("📊 Volume Profile Levels")

SYMBOLS = {"XAUUSD":"GC=F","US30":"^DJI","US100":"^NDX","BTCUSD":"BTC-USD"}
symbol = st.selectbox("Choose Symbol", list(SYMBOLS.keys()))
ticker = SYMBOLS[symbol]

st.write("Show timeframes:")
c1,c2,c3,c4 = st.columns(4)
show_m1 = c1.checkbox("M1", value=True)
show_m5 = c2.checkbox("M5", value=True)
show_m15 = c3.checkbox("M15", value=True)
show_h1 = c4.checkbox("H1", value=True)

def profile(df, rows=50):
    if df is None or df.empty: return None
    if hasattr(df.columns, 'levels'): df.columns = df.columns.get_level_values(0)
    high, low = float(df['High'].max()), float(df['Low'].min())
    step = (high-low)/rows
    if step == 0: return None
    vols = np.zeros(rows)
    for _,r in df.iterrows():
        s = max(0,min(rows-1,int((float(r['Low'])-low)//step)))
        e = max(0,min(rows-1,int((float(r['High'])-low)//step)))
        v = float(r['Volume']) if float(r['Volume'])>0 else 1000
        for i in range(s,e+1): vols[i] += v/(e-s+1)
    poc_i = int(np.argmax(vols))
    return {"poc": low+poc_i*step+step/2, "poc_vol": vols[poc_i],
            "vols":vols, "low":low, "step":step, "max":vols.max()}

def get(interval, period, bars):
    df = yf.download(ticker, period=period, interval=interval, progress=False)
    if hasattr(df.columns,'levels'): df.columns=df.columns.get_level_values(0)
    return df.tail(bars)

with st.spinner(f"Loading {symbol} M1/M5/M15/H1..."):
    data = {
        "M1":  (get("1m","1d",60),   "cyan",   show_m1),   # last 60 mins
        "M5":  (get("5m","1d",48),   "purple", show_m5),   # last 4 hours
        "M15": (get("15m","2d",16),  "orange", show_m15),  # last 4 hours
        "H1":  (get("60m","5d",24),  "red",    show_h1),   # last 24 hours
    }
    chart_df = get("5m","1d",96)  # chart candles = M5

profiles = {tf: profile(df.copy()) for tf,(df,_,_) in data.items()}

# POC boxes on top
cols = st.columns(4)
for col, tf in zip(cols, ["M1","M5","M15","H1"]):
    p = profiles[tf]
    if p: col.metric(f"{tf} POC", f"{p['poc']:.2f}", f"{int(p['poc_vol']):,} contracts")

st.write("🟢 Green = HVN (bounce) | 🟡 Yellow = LVN (fly through)")
st.caption("POC lines: Cyan=M1, Purple=M5, Orange=M15, Red=H1")

fig = go.Figure(go.Candlestick(x=chart_df.index, open=chart_df['Open'], high=chart_df['High'],
                               low=chart_df['Low'], close=chart_df['Close'], name=symbol))

rows_table = []
for tf,(df,color,show) in data.items():
    p = profiles[tf]
    if not p: continue
    if show:
        fig.add_hline(y=p['poc'], line_color=color, line_width=2,
                      annotation_text=f"{tf} POC {p['poc']:.2f} ({int(p['poc_vol']):,})")
    for i in range(50):
        ratio = p['vols'][i]/p['max'] if p['max'] else 0
        y1 = p['low']+i*p['step']; y2 = y1+p['step']
        typ = "HVN" if ratio>=0.70 else "LVN" if ratio<=0.30 else None
        if not typ: continue
        if show:
            fig.add_hrect(y0=y1,y1=y2,fillcolor="green" if typ=="HVN" else "gold",
                          opacity=0.10,line_width=0)
        rows_table.append({"TF":tf,"Type":typ,"Price From":round(y1,2),
                           "Price To":round(y2,2),"Contracts":int(p['vols'][i]),
                           "% of POC":f"{ratio*100:.0f}%"})

fig.update_layout(template="plotly_dark", height=650, xaxis_rangeslider_visible=False, title=f"{symbol} - M5 Chart")
st.plotly_chart(fig, use_container_width=True)

st.subheader("📋 All HVN / LVN Levels + Contracts")
tf_filter = st.selectbox("Filter table by timeframe", ["ALL","M1","M5","M15","H1"])
table = pd.DataFrame(rows_table)
if not table.empty:
    if tf_filter != "ALL": table = table[table["TF"]==tf_filter]
    table = table.sort_values("Contracts", ascending=False)
    st.dataframe(table, use_container_width=True, hide_index=True)

if st.button("🔄 Refresh"): st.rerun()
