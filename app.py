import streamlit as st
import yfinance as yf
import pandas as pd
import matplotlib.pyplot as plt

st.title("QQQ to US100 Levels")

qqq = yf.Ticker("QQQ")
nq = yf.Ticker("NQ=F")

qqq_price = qqq.history(period="1d")["Close"].iloc[-1]
nq_price = nq.history(period="1d")["Close"].iloc[-1]
ratio = nq_price / qqq_price

st.write(f"**QQQ:** {qqq_price:.2f}")
st.write(f"**NQ / US100:** {nq_price:.2f}")
st.write(f"**Ratio:** {ratio:.4f}")

expiry = st.selectbox("Expiry", qqq.options[:10])
chain = qqq.option_chain(expiry)

calls = chain.calls[["strike", "openInterest", "volume"]].copy()
puts = chain.puts[["strike", "openInterest", "volume"]].copy()
calls.columns = ["strike", "call_oi", "call_vol"]
puts.columns = ["strike", "put_oi", "put_vol"]

df = pd.merge(calls, puts, on="strike", how="outer").fillna(0)
df["total_oi"] = df["call_oi"] + df["put_oi"]
df["us100_level"] = (df["strike"] * ratio).round(1)
df = df[abs(df["strike"] - qqq_price) <= 30]
df = df.sort_values("total_oi", ascending=False)

st.subheader(f"Top Open Interest - {expiry}")
st.dataframe(df.head(10))

call_wall = df.loc[df["call_oi"].idxmax()]
put_wall = df.loc[df["put_oi"].idxmax()]
max_oi = df.loc[df["total_oi"].idxmax()]

st.success(f"Max OI: QQQ {max_oi.strike:.0f} = US100 {max_oi.us100_level:.0f}")
st.error(f"Call Wall Resistance: QQQ {call_wall.strike:.0f} = US100 {call_wall.us100_level:.0f}")
st.info(f"Put Wall Support: QQQ {put_wall.strike:.0f} = US100 {put_wall.us100_level:.0f}")

plot_df = df.sort_values("strike")
fig, ax = plt.subplots(figsize=(8, 6))
ax.barh(plot_df["strike"].astype(str), plot_df["call_oi"], color="green", label="Call OI")
ax.barh(plot_df["strike"].astype(str), -plot_df["put_oi"], color="red", label="Put OI")
ax.set_title(f"QQQ Open Interest {expiry}")
ax.legend()
st.pyplot(fig)