import io
import time
from datetime import date, timedelta

import numpy as np
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title='NSE Volume & Delivery Scanner', page_icon='📊', layout='wide')

CUSTOM_CSS = '''
<style>
[data-testid="stAppViewContainer"] {background:#121417; color:#fff;}
[data-testid="stSidebar"] {background:#171a1f;}
.block-container {padding-top:1.2rem;}
.scanner-title {font-size:2rem;font-weight:800;margin-bottom:.25rem;}
.sub {color:#aab0ba;margin-bottom:1rem;}
.small-note {color:#9ca3af;font-size:.85rem;}
</style>
'''
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36',
    'Accept': 'text/csv,application/csv,application/json,text/plain,*/*',
    'Accept-Language': 'en-US,en;q=0.9',
    'Referer': 'https://www.nseindia.com/get-quotes/equity',
    'X-Requested-With': 'XMLHttpRequest',
}

@st.cache_resource
def get_session():
    s = requests.Session()
    s.headers.update(HEADERS)
    try:
        s.get('https://www.nseindia.com/', timeout=12)
    except Exception:
        pass
    return s

def _num(series):
    return pd.to_numeric(series.astype(str).str.replace(',', '', regex=False).str.replace('₹','', regex=False).str.strip(), errors='coerce')

def fetch_nse_history(symbol: str, start: date, end: date, series='EQ') -> pd.DataFrame:
    """Fetch NSE price-volume-deliverable history. Tries current NSE public endpoints."""
    s = get_session()
    symbol = symbol.strip().upper()
    params_variants = [
        {
            'symbol': symbol,
            'from': start.strftime('%d-%m-%Y'),
            'to': end.strftime('%d-%m-%Y'),
            'series': series,
            'type': 'priceVolumeDeliverable',
            'csv': 'true',
        },
        {
            'symbol': symbol,
            'from': start.strftime('%d-%m-%Y'),
            'to': end.strftime('%d-%m-%Y'),
            'series': f'["{series}"]',
            'csv': 'true',
        },
    ]
    urls = [
        'https://www.nseindia.com/api/historical/securities-wise-historical-data',
        'https://www.nseindia.com/api/historical/cm/equity',
    ]
    last_error = None
    for url in urls:
        for params in params_variants:
            try:
                r = s.get(url, params=params, timeout=20)
                if r.status_code in (401,403,429):
                    s.get('https://www.nseindia.com/', timeout=10)
                    time.sleep(1)
                    r = s.get(url, params=params, timeout=20)
                r.raise_for_status()
                text = r.text.strip()
                if not text:
                    continue
                if text.startswith('{'):
                    js = r.json()
                    rows = js.get('data') or js.get('records', {}).get('data') or []
                    if rows:
                        return normalize_nse(pd.DataFrame(rows))
                else:
                    df = pd.read_csv(io.StringIO(text))
                    if not df.empty:
                        return normalize_nse(df)
            except Exception as e:
                last_error = e
    raise RuntimeError(f'NSE data fetch failed: {last_error}')

def normalize_nse(df: pd.DataFrame) -> pd.DataFrame:
    # map multiple NSE naming conventions into standard columns
    mapping = {}
    for c in df.columns:
        k = str(c).strip().lower().replace('_',' ').replace('%','pct')
        if 'timestamp' in k or k == 'date' or 'trade date' in k:
            mapping[c] = 'Date'
        elif k in ['open', 'ch opening price', 'open price'] or ('open' in k and 'price' in k):
            mapping[c] = 'Open'
        elif k in ['high', 'ch trade high price', 'high price'] or ('high' in k and 'price' in k):
            mapping[c] = 'High'
        elif k in ['low', 'ch trade low price', 'low price'] or ('low' in k and 'price' in k):
            mapping[c] = 'Low'
        elif k in ['close', 'ch closing price', 'close price', 'last price'] or ('close' in k and 'price' in k):
            mapping[c] = 'Close'
        elif 'traded quantity' in k or k in ['volume','ttl traded qty','total traded quantity']:
            mapping[c] = 'Volume'
        elif 'turnover' in k or k in ['value','ttl traded value','total traded value']:
            mapping[c] = 'Turnover'
        elif 'deliverable qty' in k or 'deliverable quantity' in k or k in ['delivery quantity','deliv qty']:
            mapping[c] = 'Delivery'
        elif 'no of trades' in k or 'number of trades' in k or k in ['trades','total trades']:
            mapping[c] = 'Trades'
    out = df.rename(columns=mapping).copy()
    needed = ['Date','Open','High','Low','Close','Volume','Turnover','Delivery','Trades']
    for c in needed:
        if c not in out.columns:
            out[c] = np.nan
    out['Date'] = pd.to_datetime(out['Date'], dayfirst=True, errors='coerce')
    for c in needed[1:]:
        out[c] = _num(out[c])
    out = out.dropna(subset=['Date','Close']).sort_values('Date').drop_duplicates('Date')
    return out[needed]

def build_scanner(df: pd.DataFrame, baseline_days=20) -> pd.DataFrame:
    d = df.copy().sort_values('Date').reset_index(drop=True)
    if d['Turnover'].isna().all():
        d['Turnover'] = d['Close'] * d['Volume']
    # NSE turnover is commonly rupees; convert to crore. Some payloads may expose lakh/crore-like values,
    # so detect obviously small values and otherwise keep rupee conversion.
    med = d['Turnover'].dropna().median() if d['Turnover'].notna().any() else np.nan
    d['Amt Inv (Cr)'] = d['Turnover'] / 1e7 if pd.notna(med) and med > 1e5 else d['Turnover']

    d['1D%'] = d['Close'].pct_change(1) * 100
    d['5D%'] = d['Close'].pct_change(5) * 100
    d['22D%'] = d['Close'].pct_change(22) * 100
    d['66D%'] = d['Close'].pct_change(66) * 100

    # Surge = current activity divided by prior rolling average, excluding current day.
    amt_base = d['Amt Inv (Cr)'].shift(1).rolling(baseline_days, min_periods=5).mean()
    vol_base = d['Volume'].shift(1).rolling(baseline_days, min_periods=5).mean()
    del_base = d['Delivery'].shift(1).rolling(baseline_days, min_periods=5).mean()
    trades_base = d['Trades'].shift(1).rolling(baseline_days, min_periods=5).mean()

    d['Amt. Surge (X)'] = d['Amt Inv (Cr)'] / amt_base
    # Screenshot has Trade Surge. Prefer number-of-trades if NSE gives it, else volume as proxy.
    trade_metric = d['Trades'] if d['Trades'].notna().any() else d['Volume']
    trade_base = trades_base if d['Trades'].notna().any() else vol_base
    d['Trade Surge (X)'] = trade_metric / trade_base
    d['Deliv. Surge (X)'] = d['Delivery'] / del_base

    cols = ['Date','Amt Inv (Cr)','Open','High','Low','Close','1D%','5D%','22D%','66D%',
            'Delivery','Amt. Surge (X)','Trade Surge (X)','Deliv. Surge (X)']
    return d[cols].sort_values('Date', ascending=False)

def style_table(df):
    fmt = {
        'Date': lambda x: x.strftime('%d %b') if pd.notna(x) else '',
        'Amt Inv (Cr)': '{:,.2f}', 'Open':'{:,.2f}','High':'{:,.2f}','Low':'{:,.2f}','Close':'{:,.2f}',
        '1D%':'{:+.2f}%','5D%':'{:+.2f}%','22D%':'{:+.2f}%','66D%':'{:+.2f}%',
        'Delivery':'{:,.0f}','Amt. Surge (X)':'{:.1f}x','Trade Surge (X)':'{:.1f}x','Deliv. Surge (X)':'{:.1f}x'
    }
    sty = df.style.format(fmt, na_rep='—')
    for c in ['1D%','5D%','22D%','66D%']:
        sty = sty.map(lambda v: 'color:#38d16a;font-weight:700' if pd.notna(v) and v >= 0 else 'color:#ff5d6c;font-weight:700', subset=[c])
    sty = sty.set_properties(**{'background-color':'#1b1f24','color':'white','border-color':'#343a40'})
    sty = sty.set_table_styles([
        {'selector':'th','props':[('background-color','#342c5f'),('color','white'),('font-weight','700'),('text-align','center')]},
        {'selector':'td','props':[('text-align','right')]},
    ])
    return sty

st.markdown('<div class="scanner-title">NSE Volume & Delivery Scanner</div>', unsafe_allow_html=True)
st.markdown('<div class="sub">Screenshot-style Historical Data table: Amount, OHLC, returns, delivery and surge multiples.</div>', unsafe_allow_html=True)

with st.sidebar:
    st.header('Scanner Settings')
    symbol = st.text_input('NSE Symbol', value='RELIANCE').strip().upper()
    series = st.selectbox('Series', ['EQ','BE','SM','ST'], index=0, help='SME stocks can use SM/ST/BE/EQ depending on listing.')
    lookback = st.slider('History (days)', 90, 730, 365, 30)
    baseline = st.slider('Surge baseline (trading days)', 5, 60, 20)
    min_amt = st.number_input('Minimum Amount (Cr)', min_value=0.0, value=0.0, step=1.0)
    min_amt_surge = st.number_input('Minimum Amt Surge (X)', min_value=0.0, value=0.0, step=0.5)
    min_deliv_surge = st.number_input('Minimum Delivery Surge (X)', min_value=0.0, value=0.0, step=0.5)
    rows = st.slider('Rows to show', 10, 300, 100, 10)

end = date.today()
start = end - timedelta(days=lookback)

try:
    with st.spinner(f'Fetching {symbol} from NSE...'):
        raw = fetch_nse_history(symbol, start, end, series)
    scanner = build_scanner(raw, baseline)
    filtered = scanner.copy()
    if min_amt > 0:
        filtered = filtered[filtered['Amt Inv (Cr)'] >= min_amt]
    if min_amt_surge > 0:
        filtered = filtered[filtered['Amt. Surge (X)'] >= min_amt_surge]
    if min_deliv_surge > 0:
        filtered = filtered[filtered['Deliv. Surge (X)'] >= min_deliv_surge]
    filtered = filtered.head(rows)

    latest = scanner.iloc[0] if len(scanner) else None
    if latest is not None:
        c1,c2,c3,c4 = st.columns(4)
        c1.metric('Latest Close', f"₹{latest['Close']:,.2f}")
        c2.metric('Amount', f"₹{latest['Amt Inv (Cr)']:,.2f} Cr")
        c3.metric('Amt Surge', '—' if pd.isna(latest['Amt. Surge (X)']) else f"{latest['Amt. Surge (X)']:.1f}x")
        c4.metric('Delivery Surge', '—' if pd.isna(latest['Deliv. Surge (X)']) else f"{latest['Deliv. Surge (X)']:.1f}x")

    st.dataframe(style_table(filtered), use_container_width=True, height=650, hide_index=True)
    csv = filtered.to_csv(index=False).encode('utf-8')
    st.download_button('Download CSV', csv, file_name=f'{symbol}_volume_delivery_scanner.csv', mime='text/csv')

    st.markdown('''<div class="small-note"><b>Calculation used:</b> Amt Inv = traded value ÷ ₹1 crore. 1D/5D/22D/66D = close-to-close return. Surge = current day ÷ previous rolling average. Trade Surge uses NSE number-of-trades when available; otherwise volume is used as a proxy. This closely reproduces the screenshot layout, but the original platform may use a proprietary surge baseline.</div>''', unsafe_allow_html=True)
except Exception as e:
    st.error(str(e))
    st.info('If NSE blocks the cloud server, run the app locally or upload an NSE CSV. Cloud IPs can sometimes receive 403/429 responses from NSE.')
