"""
NSE Daily Market Snapshot
==========================
Enter a date, click a button, get that day's NSE cash-market snapshot:
Top/Bottom 10 movers, market breadth, volume/value leaders, sector
performance, a treemap heatmap, and key index stats.

Data source: NSE's own published end-of-day archive files (no login,
no scraping of live pages) -
  - Equity bhavcopy (UDiFF format, effective from 8-Jul-2024):
    https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_<YYYYMMDD>_F_0000.csv.zip
  - Index OHLC snapshot:
    https://nsearchives.nseindia.com/content/indices/ind_close_all_<DDMMYYYY>.csv
  - Nifty 500 constituent -> sector/industry map (fetched once, cached):
    https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv

Run with:
    streamlit run app.py
"""

import io
import zipfile
from datetime import date, datetime, timedelta

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

st.set_page_config(page_title="NSE Daily Market Snapshot", layout="wide")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}

BHAVCOPY_URL = (
    "https://nsearchives.nseindia.com/content/cm/"
    "BhavCopy_NSE_CM_0_0_0_{yyyymmdd}_F_0000.csv.zip"
)
INDEX_CLOSE_URL = (
    "https://nsearchives.nseindia.com/content/indices/ind_close_all_{ddmmyyyy}.csv"
)
NIFTY500_LIST_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"

MAJOR_INDICES = ["Nifty 50", "Nifty Bank", "Nifty Midcap 100", "Nifty Smallcap 100", "Nifty 500"]


# --------------------------------------------------------------------------
# Data fetchers (cached so re-runs / widget interactions don't re-download)
# --------------------------------------------------------------------------

def _get_session():
    s = requests.Session()
    s.headers.update(HEADERS)
    try:
        # Warm up: NSE sometimes wants an initial hit to the site before
        # archive files will serve cleanly. Best effort - ignore failures.
        s.get("https://www.nseindia.com", timeout=8)
    except requests.RequestException:
        pass
    return s


@st.cache_data(show_spinner=False, ttl=60 * 60 * 24)
def fetch_bhavcopy(trade_date: date) -> pd.DataFrame:
    """Download and parse the CM UDiFF bhavcopy for a given date.

    Returns a DataFrame of the EQ series rows, or an empty DataFrame with
    an attached error message accessible via df.attrs['error'] if the
    file could not be fetched (holiday, weekend, no data yet, etc).
    """
    yyyymmdd = trade_date.strftime("%Y%m%d")
    url = BHAVCOPY_URL.format(yyyymmdd=yyyymmdd)
    session = _get_session()

    try:
        resp = session.get(url, timeout=20)
    except requests.RequestException as e:
        df = pd.DataFrame()
        df.attrs["error"] = f"Network error reaching NSE: {e}"
        return df

    if resp.status_code != 200 or len(resp.content) < 200:
        df = pd.DataFrame()
        df.attrs["error"] = (
            f"NSE returned status {resp.status_code} for {trade_date:%d-%b-%Y}. "
            "This usually means it was a weekend/trading holiday, the date is in "
            "the future, or the file simply isn't published yet."
        )
        return df

    try:
        zf = zipfile.ZipFile(io.BytesIO(resp.content))
        csv_name = zf.namelist()[0]
        raw = pd.read_csv(zf.open(csv_name))
    except Exception as e:
        df = pd.DataFrame()
        df.attrs["error"] = f"Could not parse bhavcopy file: {e}"
        return df

    raw.columns = [c.strip() for c in raw.columns]

    # Keep only the cash-market, regular equity (EQ) series rows.
    df = raw[(raw["Sgmt"] == "CM") & (raw["SctySrs"] == "EQ")].copy()

    numeric_cols = [
        "OpnPric", "HghPric", "LwPric", "ClsPric", "PrvsClsgPric",
        "TtlTradgVol", "TtlTrfVal", "TtlNbOfTxsExctd",
    ]
    for c in numeric_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    df = df.dropna(subset=["ClsPric", "PrvsClsgPric"])
    df = df[df["PrvsClsgPric"] > 0]
    df["PctChange"] = (df["ClsPric"] - df["PrvsClsgPric"]) / df["PrvsClsgPric"] * 100
    df["Symbol"] = df["TckrSymb"]

    return df


@st.cache_data(show_spinner=False, ttl=60 * 60 * 24)
def fetch_index_snapshot(trade_date: date) -> pd.DataFrame:
    ddmmyyyy = trade_date.strftime("%d%m%Y")
    url = INDEX_CLOSE_URL.format(ddmmyyyy=ddmmyyyy)
    session = _get_session()
    try:
        resp = session.get(url, timeout=20)
        if resp.status_code != 200:
            return pd.DataFrame()
        df = pd.read_csv(io.StringIO(resp.text))
        df.columns = [c.strip() for c in df.columns]
        return df
    except Exception:
        return pd.DataFrame()


@st.cache_data(show_spinner=False, ttl=60 * 60 * 24 * 7)
def fetch_sector_map() -> pd.DataFrame:
    session = _get_session()
    try:
        resp = session.get(NIFTY500_LIST_URL, timeout=20)
        if resp.status_code != 200:
            return pd.DataFrame(columns=["Symbol", "Industry"])
        df = pd.read_csv(io.StringIO(resp.text))
        df.columns = [c.strip() for c in df.columns]
        df = df.rename(columns={"Symbol": "Symbol", "Industry": "Industry"})
        return df[["Symbol", "Industry"]]
    except Exception:
        return pd.DataFrame(columns=["Symbol", "Industry"])


def previous_weekday(d: date) -> date:
    prev = d - timedelta(days=1)
    while prev.weekday() >= 5:  # Sat=5, Sun=6
        prev -= timedelta(days=1)
    return prev


# --------------------------------------------------------------------------
# UI
# --------------------------------------------------------------------------

st.title("📊 NSE Daily Market Snapshot")
st.caption(
    "Pick a trading date, hit **Get Snapshot**, and see the day's top/bottom "
    "movers, breadth, volume leaders, sector performance and more — pulled "
    "live from NSE's own end-of-day archive files."
)

col_date, col_btn = st.columns([3, 1])
with col_date:
    selected_date = st.date_input(
        "Trading date",
        value=previous_weekday(date.today()),
        max_value=date.today(),
    )
with col_btn:
    st.write("")
    st.write("")
    go = st.button("Get Snapshot", type="primary", use_container_width=True)

if "last_run" not in st.session_state:
    st.session_state.last_run = None

if go:
    st.session_state.last_run = selected_date

if st.session_state.last_run is None:
    st.info("Choose a date and click **Get Snapshot** to load the market data.")
    st.stop()

trade_date = st.session_state.last_run

with st.spinner(f"Fetching NSE bhavcopy for {trade_date:%d-%b-%Y}..."):
    df = fetch_bhavcopy(trade_date)

if df.empty:
    st.error(df.attrs.get("error", "No data found for this date."))
    st.stop()

with st.spinner("Fetching index & sector reference data..."):
    idx_df = fetch_index_snapshot(trade_date)
    sector_map = fetch_sector_map()

df = df.merge(sector_map, on="Symbol", how="left")
df["Industry"] = df["Industry"].fillna("Other / Not in Nifty 500")

st.success(f"Loaded {len(df):,} stocks (EQ series) for {trade_date:%A, %d %B %Y}")

# --------------------------------------------------------------------------
# Key index stats
# --------------------------------------------------------------------------

if not idx_df.empty:
    st.subheader("Key Index Levels")
    name_col = "Index Name" if "Index Name" in idx_df.columns else idx_df.columns[0]
    show_df = idx_df[idx_df[name_col].isin(MAJOR_INDICES)]
    if show_df.empty:
        show_df = idx_df.head(6)
    cols = st.columns(len(show_df)) if len(show_df) else []
    open_col = next((c for c in idx_df.columns if "Open" in c), None)
    close_col = next((c for c in idx_df.columns if "Clos" in c), None)
    chg_col = next((c for c in idx_df.columns if "Change(%)" in c or "% Change" in c), None)
    def _to_float(val):
        try:
            return float(str(val).replace(",", "").replace("%", "").strip())
        except (TypeError, ValueError):
            return None

    for i, (_, row) in enumerate(show_df.iterrows()):
        with cols[i]:
            chg_val = _to_float(row.get(chg_col)) if chg_col else None
            close_val = _to_float(row.get(close_col)) if close_col else None
            delta = f"{chg_val:.2f}%" if chg_val is not None else None
            st.metric(
                row[name_col],
                f"{close_val:,.2f}" if close_val is not None else "-",
                delta=delta,
            )
    st.divider()

# --------------------------------------------------------------------------
# Market breadth
# --------------------------------------------------------------------------

advancers = int((df["PctChange"] > 0).sum())
decliners = int((df["PctChange"] < 0).sum())
unchanged = int((df["PctChange"] == 0).sum())

b1, b2, b3, b4 = st.columns(4)
b1.metric("Advancers", advancers)
b2.metric("Decliners", decliners)
b3.metric("Unchanged", unchanged)
b4.metric("Adv/Dec Ratio", f"{advancers / decliners:.2f}" if decliners else "∞")

breadth_fig = px.pie(
    names=["Advancers", "Decliners", "Unchanged"],
    values=[advancers, decliners, unchanged],
    color=["Advancers", "Decliners", "Unchanged"],
    color_discrete_map={"Advancers": "#2ecc71", "Decliners": "#e74c3c", "Unchanged": "#95a5a6"},
    hole=0.55,
    title="Market Breadth",
)
st.plotly_chart(breadth_fig, use_container_width=True)

st.divider()

# --------------------------------------------------------------------------
# Top 10 / Bottom 10 movers
# --------------------------------------------------------------------------

st.subheader("Top 10 & Bottom 10 — 1-Day Price Return (%)")

display_cols = {
    "Symbol": "Symbol",
    "FinInstrmNm": "Company",
    "PrvsClsgPric": "Prev Close",
    "ClsPric": "Close",
    "PctChange": "% Change",
    "TtlTradgVol": "Volume",
    "Industry": "Sector",
}
avail_cols = [c for c in display_cols if c in df.columns]

top10 = df.sort_values("PctChange", ascending=False).head(10)[avail_cols].rename(columns=display_cols)
bottom10 = df.sort_values("PctChange", ascending=True).head(10)[avail_cols].rename(columns=display_cols)

t1, t2 = st.columns(2)
with t1:
    st.markdown("**🟢 Top 10 Gainers**")
    st.dataframe(
        top10.style.format({"Prev Close": "{:.2f}", "Close": "{:.2f}", "% Change": "{:+.2f}%", "Volume": "{:,.0f}"}),
        use_container_width=True, hide_index=True,
    )
with t2:
    st.markdown("**🔴 Bottom 10 Losers**")
    st.dataframe(
        bottom10.style.format({"Prev Close": "{:.2f}", "Close": "{:.2f}", "% Change": "{:+.2f}%", "Volume": "{:,.0f}"}),
        use_container_width=True, hide_index=True,
    )

st.divider()

# --------------------------------------------------------------------------
# Volume / value leaders
# --------------------------------------------------------------------------

st.subheader("Most Active Stocks")

v1, v2 = st.columns(2)
vol_cols = [c for c in ["Symbol", "FinInstrmNm", "TtlTradgVol", "PctChange"] if c in df.columns]
val_cols = [c for c in ["Symbol", "FinInstrmNm", "TtlTrfVal", "PctChange"] if c in df.columns]

with v1:
    st.markdown("**By Traded Volume (shares)**")
    top_vol = df.sort_values("TtlTradgVol", ascending=False).head(10)[vol_cols].rename(
        columns={"FinInstrmNm": "Company", "TtlTradgVol": "Volume", "PctChange": "% Change"}
    )
    st.dataframe(
        top_vol.style.format({"Volume": "{:,.0f}", "% Change": "{:+.2f}%"}),
        use_container_width=True, hide_index=True,
    )
with v2:
    st.markdown("**By Traded Value (₹)**")
    top_val = df.sort_values("TtlTrfVal", ascending=False).head(10)[val_cols].rename(
        columns={"FinInstrmNm": "Company", "TtlTrfVal": "Value (₹ lakh)", "PctChange": "% Change"}
    )
    st.dataframe(
        top_val.style.format({"Value (₹ lakh)": "{:,.0f}", "% Change": "{:+.2f}%"}),
        use_container_width=True, hide_index=True,
    )

st.divider()

# --------------------------------------------------------------------------
# Sector-wise performance
# --------------------------------------------------------------------------

st.subheader("Sector-wise Performance")

sector_perf = (
    df[df["Industry"] != "Other / Not in Nifty 500"]
    .groupby("Industry")
    .agg(avg_return=("PctChange", "mean"), count=("Symbol", "size"))
    .reset_index()
    .sort_values("avg_return", ascending=False)
)

if not sector_perf.empty:
    sector_fig = px.bar(
        sector_perf,
        x="avg_return",
        y="Industry",
        orientation="h",
        color="avg_return",
        color_continuous_scale="RdYlGn",
        text=sector_perf["avg_return"].map(lambda x: f"{x:+.2f}%"),
        labels={"avg_return": "Avg % Change", "Industry": ""},
        title="Average 1-Day Return by Sector (Nifty 500 universe)",
    )
    sector_fig.update_layout(yaxis={"categoryorder": "total ascending"}, height=650)
    st.plotly_chart(sector_fig, use_container_width=True)
else:
    st.info("Sector mapping unavailable for this session.")

st.divider()

# --------------------------------------------------------------------------
# Heatmap (treemap) - sector -> stock, sized by value traded, colored by return
# --------------------------------------------------------------------------

st.subheader("Market Heatmap")
st.caption("Box size = value traded · Color = 1-day % return")

heat_df = df[df["Industry"] != "Other / Not in Nifty 500"].copy()
heat_df = heat_df[heat_df["TtlTrfVal"] > 0]
if not heat_df.empty:
    heat_fig = px.treemap(
        heat_df,
        path=["Industry", "Symbol"],
        values="TtlTrfVal",
        color="PctChange",
        color_continuous_scale="RdYlGn",
        color_continuous_midpoint=0,
        range_color=[-5, 5],
        hover_data={"PctChange": ":.2f"},
    )
    heat_fig.update_layout(height=650, margin=dict(t=10, l=10, r=10, b=10))
    st.plotly_chart(heat_fig, use_container_width=True)
else:
    st.info("Not enough sector-mapped data to build a heatmap for this date.")

st.divider()
st.caption(
    "Data: NSE end-of-day CM UDiFF bhavcopy, index close file and Nifty 500 "
    "constituent list, all fetched directly from nsearchives.nseindia.com. "
    "For informational use only — not investment advice."
)