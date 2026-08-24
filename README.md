
# NSE / SME Volume Scanner

## Files
- `app.py`
- `requirements.txt`

## Deploy on Streamlit Community Cloud
1. Open your GitHub repository.
2. Replace the old `app.py` with this `app.py`.
3. Replace/create `requirements.txt`.
4. Commit the changes.
5. Open Streamlit Community Cloud and reboot/redeploy the app.

## Symbol format
Use only the trading symbol:
- RELIANCE
- TCS
- INFY

The app automatically tries:
1. SYMBOL.NS
2. SYMBOL.BO

## Why this fixes the CSV error
The old error:
`Error tokenizing data. C error: Expected 1 fields in line 4, saw 2`
typically happens when code tries to parse a non-CSV response as CSV.

This version does not use the NSE CSV endpoint for OHLCV data. It uses a fallback market-data feed via `yfinance`, so the CSV parser error is avoided.

## Important
Yahoo market data can be delayed and does not provide official NSE delivery quantity or delivery percentage. Those values are shown as N/A instead of being fabricated.
