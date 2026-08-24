# NSE Volume & Delivery Scanner

A Streamlit scanner reproducing the screenshot-style columns:

- Date
- Amt Inv (Cr)
- Open / High / Low / Close
- 1D% / 5D% / 22D% / 66D%
- Delivery
- Amt. Surge (X)
- Trade Surge (X)
- Deliv. Surge (X)

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Deploy on Streamlit Community Cloud

1. Create a GitHub repository.
2. Upload `app.py` and `requirements.txt`.
3. Open Streamlit Community Cloud and create an app from that repository.
4. Main file path: `app.py`.
5. Deploy.

## Notes

The app fetches NSE's public historical price/volume/deliverable data. NSE sometimes blocks cloud IPs (403/429). Local execution usually works more reliably.

The screenshot's exact proprietary surge formula is not publicly known. This app defines surge as current activity divided by the previous N-trading-day average (default 20 days). You can change the baseline from the sidebar.
