import streamlit as st
import yfinance as yf
import pandas as pd
import matplotlib.pyplot as plt

st.title("Options Levels Converter")

market = st.selectbox("Choose Market", ["US100", "Gold (XAUUSD)"])

if market == "US100":
    etf_symbol = "QQQ"
    futures_symbol = "NQ=F"
    fallback_symbol = "^NDX"
    target_name = "US100"
else:
    etf_symbol = "GLD"
    futures_symbol = "GC=F"
    fallback_symbol = "GLD"  # no fallback, will use ratio ~10 if fails
    target_name = "XAUUSD"

def get_price(symbol):
    try:
        hist = yf.Ticker(symbol).history(period="5d")
        if hist.empty:
            return None
        return hist["Close"].dropna().iloc[-1]
    except:
        return None

etf = yf.Ticker(etf_symbol)
etf_price = get_price(etf_symbol)
futures_price = get_price(futures_symbol)

if futures_price is None and market == "US100":
    futures_price = get_price(fallback_symbol)

if etf_price is None or futures_price is None:
    st.error("Price data unavailable, market closed or Yahoo delay. Try again later.")
    st.stop()

ratio = futures_price / etf_price

st.write(f"**{etf_symbol}:** {etf_price:.2f}")
st.write(f"**{target_name}:** {futures_price:.2f}")
st.write(f"**Ratio:** {ratio:.4f}")

if not etf.options:
    st.error(f"No {etf_symbol} expiry data available.")
    st.stop()

expiry = st.selectbox("Expiry", etf.options[:10])
chain = etf.option_chain(expiry)

calls = chain.calls[["strike", "openInterest", "volume"]].copy()
puts = chain.puts[["strike", "openInterest", "volume"]].copy()
calls.columns = ["strike", "call_oi", "call_vol"]
puts.columns = ["strike", "put_oi", "put_vol"]

df = pd.merge(calls, puts, on="strike", how="outer").fillna(0)
df["total_oi"] = df["call_oi"] + df["put_oi"]
df["level"] = (df["strike"] * ratio).round(1)

# Range filter: QQQ +-30, GLD +-15 (GLD moves less)
price_range = 30 if market == "US100" else 15
df = df[abs(df["strike"] - etf_price) <= price_range]
df = df.sort_values("total_oi", ascending=False)

st.subheader(f"Top Open Interest - {expiry}")
st.dataframe(df.head(10))

call_wall = df.loc[df["call_oi"].idxmax()]
put_wall = df.loc[df["put_oi"].idxmax()]
max_oi = df.loc[df["total_oi"].idxmax()]

st.success(f"Max OI: {etf_symbol} {max_oi.strike:.0f} = {target_name} {max_oi.level:.0f}")
st.error(f"Call Wall Resistance: {etf_symbol} {call_wall.strike:.0f} = {target_name} {call_wall.level:.0f}")
st.info(f"Put Wall Support: {etf_symbol} {put_wall.strike:.0f} = {target_name} {put_wall.level:.0f}")

plot_df = df.sort_values("strike")
fig, ax = plt.subplots(figsize=(8, 6))
ax.barh(plot_df["strike"].astype(str), plot_df["call_oi"], color="green", label="Call OI")
ax.barh(plot_df["strike"].astype(str), -plot_df["put_oi"], color="red", label="Put OI")
ax.set_title(f"{etf_symbol} Open Interest {expiry}")
ax.legend()
st.pyplot(fig)