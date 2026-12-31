import yfinance as yf
import pandas as pd
import matplotlib.pyplot as plt
from datetime import datetime

# ---------- SETTINGS ----------
EXPIRY = None          # None = nearest expiry, or "2027-01-04"
TOP_N = 10             # top strikes to show
STRIKE_RANGE = 30      # only strikes within $30 of QQQ price

# ---------- GET PRICES ----------
qqq = yf.Ticker("QQQ")
nq = yf.Ticker("NQ=F")  # Nasdaq futures, proxy for US100

qqq_price = qqq.history(period="1d")["Close"].iloc[-1]
nq_price = nq.history(period="1d")["Close"].iloc[-1]
ratio = nq_price / qqq_price

print(f"QQQ: {qqq_price:.2f}")
print(f"NQ/US100: {nq_price:.2f}")
print(f"Ratio: {ratio:.4f}  (QQQ 1 point = {ratio:.1f} NQ points)")

# ---------- GET OPTIONS ----------
expiries = qqq.options
print("Available expiries:", expiries[:6])

expiry = EXPIRY if EXPIRY in expiries else expiries[0]
chain = qqq.option_chain(expiry)

calls = chain.calls[["strike", "openInterest", "volume"]].copy()
puts = chain.puts[["strike", "openInterest", "volume"]].copy()
calls.columns = ["strike", "call_oi", "call_vol"]
puts.columns = ["strike", "put_oi", "put_vol"]

df = pd.merge(calls, puts, on="strike", how="outer").fillna(0)
df["total_oi"] = df["call_oi"] + df["put_oi"]
df["total_vol"] = df["call_vol"] + df["put_vol"]
df["us100_level"] = (df["strike"] * ratio).round(1)
df["distance_nq"] = (df["us100_level"] - nq_price).round(1)

# filter near price
df = df[abs(df["strike"] - qqq_price) <= STRIKE_RANGE]
df = df.sort_values("total_oi", ascending=False)

print(f"\n=== QQQ Expiry: {expiry} ===")
print(df.head(TOP_N).to_string(index=False))

# ---------- KEY LEVELS ----------
call_wall = df.loc[df["call_oi"].idxmax()]
put_wall = df.loc[df["put_oi"].idxmax()]
max_oi = df.loc[df["total_oi"].idxmax()]

print(f"\nMax OI strike : QQQ {max_oi.strike:.0f} = US100 {max_oi.us100_level:.0f}  OI {max_oi.total_oi:.0f}")
print(f"Call wall     : QQQ {call_wall.strike:.0f} = US100 {call_wall.us100_level:.0f}  Call OI {call_wall.call_oi:.0f}")
print(f"Put wall      : QQQ {put_wall.strike:.0f} = US100 {put_wall.us100_level:.0f}  Put OI {put_wall.put_oi:.0f}")

# max pain
def max_pain(data):
    strikes = data["strike"].values
    best, best_loss = None, float("inf")
    for s in strikes:
        loss = ((s - strikes).clip(min=0) * data["call_oi"]).sum() + \
               ((strikes - s).clip(min=0) * data["put_oi"]).sum()
        if loss < best_loss:
            best, best_loss = s, loss
    return best

mp = max_pain(df)
print(f"Max pain      : QQQ {mp:.0f} = US100 {mp * ratio:.0f}")

# ---------- SAVE + CHART ----------
df.to_csv(f"qqq_oi_{expiry}.csv", index=False)

plot_df = df.sort_values("strike")
plt.figure(figsize=(10, 7))
plt.barh(plot_df["strike"].astype(str), plot_df["call_oi"], color="green", label="Call OI")
plt.barh(plot_df["strike"].astype(str), -plot_df["put_oi"], color="red", label="Put OI")
plt.axhline(y=str(round(qqq_price)), color="white", linestyle="--")
plt.title(f"QQQ Open Interest {expiry} | QQQ {qqq_price:.2f} | NQ {nq_price:.0f}")
plt.xlabel("Open Interest")
plt.ylabel("QQQ Strike")
plt.legend()
plt.tight_layout()
plt.savefig(f"qqq_oi_{expiry}.png", dpi=150)
plt.show()

print(f"\nSaved qqq_oi_{expiry}.csv and .png")