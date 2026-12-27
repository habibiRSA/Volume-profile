import streamlit as st
import requests
import numpy as np
import pandas as pd
import json
import io
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import streamlit.components.v1 as components
st.set_page_config(layout="wide")
st.markdown("""<style>
.block-container{padding:0.5rem 0.5rem}
div[data-testid="stDataFrame"]{font-size:12px}
</style>""",unsafe_allow_html=True)
U = chr(95)
toDatetime = getattr(pd,"to"+U+"datetime")
SYMBOLS = {
 "BTCUSD":("binance","BTCUSDT"),
 "ETHUSD":("binance","ETHUSDT"),
 "GOLD-PAXG":("binance","PAXGUSDT"),
 "US100":("okx","US100-USDT-SWAP"),
 "US30":("okx","US30-USDT-SWAP")}
TF = {"M5":"5m","M15":"15m","H1":"1h"}
TFOKX = {"M5":"5m","M15":"15m","H1":"1H"}
c1,c2 = st.columns([3,1])
symbol = c1.selectbox("Symbol",list(SYMBOLS))
tf = c2.selectbox("TF",["M5","M15","H1"],index=0)
with st.popover("Menu"):
 showBook = st.checkbox("Order Book",False)
 showWall = st.checkbox("Walls + Absorption",True)
 showLiq = st.checkbox("Liquidation + Whale bubble",True)
 onlyLikely = st.checkbox("Only likely tap OB",True)
 showGex = st.checkbox("GEX Graph",True)
 showVP = st.checkbox("Volume Profile Visible Range",True)
 showFixedVP = st.checkbox("Volume Profile Fixed Range Today",True)
source,code = SYMBOLS[symbol]
isGold = "GOLD" in symbol
tfSec={"M5":300,"M15":900,"H1":3600}[tf]

def money(x):
 if abs(x)>=1e9: return f"${x/1e9:+.2f}B"
 return f"${x/1e6:+.0f}M"

def getData(t):
 if source=="binance":
  d = requests.get("https://data-api.binance.vision/api/v3