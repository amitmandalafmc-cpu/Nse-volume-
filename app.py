
import streamlit as st
import pandas as pd
import numpy as np
import yfinance as yf
from datetime import datetime, timedelta

st.set_page_config(
    page_title="NSE Volume Scanner",
    page_icon="📊",
    layout="wide"
)

st.title("📊 NSE / SME Volume Analysis Scanner")
st.caption("Robust version: avoids CSV tokenizing errors and uses Yahoo Finance fallback data.")

# -----------------------------
# Helpers
# -----------------------------
def normalize_symbol(symbol: str) -> str:
    symbol = (symbol or "").strip().upper()
    symbol = symbol.replace("NSE:", "").replace("BSE:", "")
    symbol = symbol.replace(".NS", "").replace(".BO", "")
    return symbol

@st.cache_data(ttl=300, show_spinner=False)
def download_history(symbol: str, period="6mo", interval="1d"):
    """
    Fetch using yfinance. Try NSE first, then BSE.
    Returns (dataframe, used_ticker).
    """
    base = normalize_symbol(symbol)
    candidates = [f"{base}.NS", f"{base}.BO"]

    last_error = None
    for ticker in candidates:
        try:
            df = yf.download(
                ticker,
                period=period,
                interval=interval,
                auto_adjust=False,
                progress=False,
                threads=False,
                timeout=15
            )

            if df is None or df.empty:
                continue

            # yfinance can return MultiIndex columns
            if isinstance(df.columns, pd.MultiIndex):
                # Prefer first level if OHLCV are there
                if set(["Open", "High", "Low", "Close", "Volume"]).issubset(set(df.columns.get_level_values(0))):
                    df.columns = df.columns.get_level_values(0)
                else:
                    df.columns = [
                        c[0] if isinstance(c, tuple) else c for c in df.columns
                    ]

            required = {"Open", "High", "Low", "Close", "Volume"}
            if not required.issubset(df.columns):
                continue

            df = df.copy()
            df.index = pd.to_datetime(df.index)
            df = df.dropna(subset=["Close"])
            if len(df) >= 5:
                return df, ticker

        except Exception as e:
            last_error = e

    if last_error:
        raise RuntimeError(str(last_error))
    raise RuntimeError(
        f"No market data found for {base}. "
        "Check the NSE/BSE symbol spelling."
    )

def safe_div(a, b):
    try:
        if b is None or pd.isna(b) or float(b) == 0:
            return np.nan
        return float(a) / float(b)
    except Exception:
        return np.nan

def calculate_metrics(df: pd.DataFrame):
    d = df.copy()

    for c in ["Open", "High", "Low", "Close", "Volume"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")

    d["Prev Close"] = d["Close"].shift(1)
    d["Price Change %"] = ((d["Close"] - d["Prev Close"]) / d["Prev Close"]) * 100
    d["Value Traded"] = d["Close"] * d["Volume"]

    # Moving-average volume windows
    d["Avg Vol 5D"] = d["Volume"].rolling(5).mean()
    d["Avg Vol 10D"] = d["Volume"].rolling(10).mean()
    d["Avg Vol 20D"] = d["Volume"].rolling(20).mean()

    d["Vol Ratio 5D"] = d["Volume"] / d["Avg Vol 5D"]
    d["Vol Ratio 10D"] = d["Volume"] / d["Avg Vol 10D"]
    d["Vol Ratio 20D"] = d["Volume"] / d["Avg Vol 20D"]

    # Delivery quantity is not available from Yahoo.
    # Keep as N/A instead of fabricating.
    return d

def inr(x):
    if x is None or pd.isna(x):
        return "-"
    x = float(x)
    if abs(x) >= 1e7:
        return f"₹{x/1e7:,.2f} Cr"
    if abs(x) >= 1e5:
        return f"₹{x/1e5:,.2f} L"
    return f"₹{x:,.2f}"

def num(x):
    if x is None or pd.isna(x):
        return "-"
    return f"{float(x):,.0f}"

def pct(x):
    if x is None or pd.isna(x):
        return "-"
    return f"{float(x):.2f}%"

def ratio(x):
    if x is None or pd.isna(x):
        return "-"
    return f"{float(x):.2f}x"

# -----------------------------
# Sidebar
# -----------------------------
with st.sidebar:
    st.header("Scanner Settings")
    symbol_input = st.text_input(
        "NSE/BSE Symbol",
        value="RELIANCE",
        placeholder="Example: RELIANCE, TCS, INFY"
    )
    period = st.selectbox(
        "History Period",
        ["1mo", "3mo", "6mo", "1y", "2y"],
        index=2
    )
    run = st.button("🔍 Scan Stock", type="primary", use_container_width=True)

st.info(
    "Enter only the trading symbol. Example: `RELIANCE`. "
    "The app automatically tries `.NS` first and `.BO` as fallback."
)

if run or symbol_input:
    symbol = normalize_symbol(symbol_input)

    if not symbol:
        st.warning("Please enter a stock symbol.")
        st.stop()

    try:
        with st.spinner(f"Fetching market data for {symbol}..."):
            raw, used_ticker = download_history(symbol, period=period, interval="1d")
            df = calculate_metrics(raw)

        latest = df.iloc[-1]
        previous = df.iloc[-2] if len(df) >= 2 else latest

        st.success(f"Data loaded successfully: **{used_ticker}**")
        st.caption(
            "Source: Yahoo Finance market feed. Prices may be delayed. "
            "No NSE CSV parsing is used, so the 'Expected 1 fields...' error is avoided."
        )

        # -----------------------------
        # Top metrics
        # -----------------------------
        c1, c2, c3, c4, c5 = st.columns(5)

        close = latest["Close"]
        change_pct = latest["Price Change %"]
        volume = latest["Volume"]
        value_traded = latest["Value Traded"]
        vol_ratio_20 = latest["Vol Ratio 20D"]

        c1.metric("Last Price", f"₹{close:,.2f}", pct(change_pct))
        c2.metric("Volume", num(volume))
        c3.metric("Traded Value", inr(value_traded))
        c4.metric("20D Avg Volume", num(latest["Avg Vol 20D"]))
        c5.metric("Volume Surge", ratio(vol_ratio_20))

        st.divider()

        # -----------------------------
        # Detailed table
        # -----------------------------
        st.subheader("Volume Analysis")

        analysis = pd.DataFrame(
            [
                ["Symbol", symbol],
                ["Exchange Ticker Used", used_ticker],
                ["Date", df.index[-1].strftime("%d-%m-%Y")],
                ["Open", f"₹{latest['Open']:,.2f}"],
                ["High", f"₹{latest['High']:,.2f}"],
                ["Low", f"₹{latest['Low']:,.2f}"],
                ["Close / LTP", f"₹{latest['Close']:,.2f}"],
                ["Previous Close", f"₹{previous['Close']:,.2f}"],
                ["Price Change %", pct(change_pct)],
                ["Total Volume", num(volume)],
                ["5-Day Avg Volume", num(latest["Avg Vol 5D"])],
                ["10-Day Avg Volume", num(latest["Avg Vol 10D"])],
                ["20-Day Avg Volume", num(latest["Avg Vol 20D"])],
                ["Volume vs 5D Avg", ratio(latest["Vol Ratio 5D"])],
                ["Volume vs 10D Avg", ratio(latest["Vol Ratio 10D"])],
                ["Volume vs 20D Avg", ratio(latest["Vol Ratio 20D"])],
                ["Approx. Traded Value", inr(value_traded)],
                ["Delivery Quantity", "N/A"],
                ["Delivery %", "N/A"],
            ],
            columns=["Metric", "Value"]
        )

        st.dataframe(
            analysis,
            use_container_width=True,
            hide_index=True
        )

        # -----------------------------
        # Signal
        # -----------------------------
        st.subheader("Volume Signal")

        vr = latest["Vol Ratio 20D"]

        if pd.isna(vr):
            st.warning("Not enough historical candles to calculate the 20-day volume ratio.")
        elif vr >= 2:
            st.error(f"🔥 Very High Volume: {vr:.2f}x of 20-day average")
        elif vr >= 1.5:
            st.warning(f"⚡ High Volume: {vr:.2f}x of 20-day average")
        elif vr >= 1:
            st.success(f"✅ Above Average Volume: {vr:.2f}x")
        else:
            st.info(f"ℹ️ Below Average Volume: {vr:.2f}x")

        # -----------------------------
        # Recent history
        # -----------------------------
        st.subheader("Recent Trading Data")

        show = df.tail(20).copy()
        show["Date"] = show.index.strftime("%d-%m-%Y")
        show = show[
            [
                "Date", "Open", "High", "Low", "Close", "Volume",
                "Avg Vol 20D", "Vol Ratio 20D", "Value Traded"
            ]
        ]

        show.columns = [
            "Date", "Open", "High", "Low", "Close", "Volume",
            "20D Avg Volume", "Volume Ratio", "Traded Value"
        ]

        st.dataframe(
            show.sort_index(ascending=False),
            use_container_width=True,
            hide_index=True,
            column_config={
                "Open": st.column_config.NumberColumn(format="₹%.2f"),
                "High": st.column_config.NumberColumn(format="₹%.2f"),
                "Low": st.column_config.NumberColumn(format="₹%.2f"),
                "Close": st.column_config.NumberColumn(format="₹%.2f"),
                "Volume": st.column_config.NumberColumn(format="%,.0f"),
                "20D Avg Volume": st.column_config.NumberColumn(format="%,.0f"),
                "Volume Ratio": st.column_config.NumberColumn(format="%.2fx"),
                "Traded Value": st.column_config.NumberColumn(format="₹%,.0f"),
            }
        )

        # -----------------------------
        # Chart
        # -----------------------------
        st.subheader("Volume Chart")
        chart_df = df[["Volume", "Avg Vol 20D"]].dropna(how="all")
        st.line_chart(chart_df, use_container_width=True)

        st.caption(
            "Note: Official NSE delivery quantity / delivery percentage is not supplied by "
            "Yahoo Finance, so this app deliberately shows those fields as N/A rather than "
            "displaying incorrect values."
        )

    except Exception as e:
        st.error("Unable to fetch market data.")
        st.code(str(e))
        st.markdown(
            """
**Try these checks:**
- Enter the exact exchange symbol, for example `RELIANCE`, `TCS`, `INFY`.
- Do not enter spaces or company full name.
- For SME stocks, enter the exact trading symbol shown by NSE.
- Some newly listed SME symbols may not yet be available from the fallback feed.
            """
        )
