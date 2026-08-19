# NSE Daily Market Snapshot

Pick a date, click **Get Snapshot**, and see that day's NSE cash-market
picture: Top 10 / Bottom 10 movers by 1-day return, market breadth,
volume & value leaders, sector-wise performance, a treemap heatmap, and
key index levels — all pulled live from NSE's own published end-of-day
files (no login required).

## Setup

```bash
pip install -r requirements.txt
streamlit run app.py
```

This opens the app in your browser (usually `http://localhost:8501`).

## Notes on the data source

- **Equity prices**: NSE's CM UDiFF bhavcopy
  (`BhavCopy_NSE_CM_0_0_0_<date>_F_0000.csv.zip`) — this is the file
  NSE has published since 8-Jul-2024 (older `sec_bhavdata_full` links
  are discontinued). It already contains `PrvsClsgPric` (previous
  close), so 1-day return is computed directly, no second date lookup
  needed.
- **Index levels**: NSE's `ind_close_all_<date>.csv`.
- **Sector/industry tags**: NSE's Nifty 500 constituent list
  (`ind_nifty500list.csv`). Stocks outside the Nifty 500 universe won't
  have a sector tag and are excluded from the sector chart and heatmap
  but still appear in the Top/Bottom 10 and volume/value tables.

## If a date returns "no data"

- It was a weekend or a trading holiday (NSE Bhavcopy exists only for
  trading days — check the NSE holiday calendar).
- The date is today and the file hasn't been published yet (NSE
  usually posts end-of-day files by ~8–9 PM IST).
- NSE occasionally rate-limits or blocks requests without a browser
  session. The app tries to warm up a session first; if you still hit
  errors, wait a minute and retry, or rerun from a different network
  (corporate proxies sometimes get blocked by NSE's WAF).

## Extending it

The whole thing is one file (`app.py`), organized as: fetchers at the
top (each `@st.cache_data`-cached so repeat clicks are instant), then
the UI sections in order (index stats → breadth → top/bottom 10 →
volume/value leaders → sector bars → heatmap). Rolling/multi-day trend
analysis was left out of this version since it means fetching several
days of bhavcopy per view — straightforward to bolt on by looping
`fetch_bhavcopy` over a date range and stitching the closes into a
returns series if you want it next.
