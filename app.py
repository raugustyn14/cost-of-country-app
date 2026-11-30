"""
Canada Economic Monitor - Streamlit dashboard.

Question: Is Canada's economy slowing while inflation returns to the Bank of Canada's 2% target,
and how are the policy rate, bond yields and the exchange rate responding?

Data come from the Bank of Canada (Valet API) and Statistics Canada (WDS API); see data_pipeline.py.
Refresh schedule:
  * the app re-fetches all series when its cache expires (hourly) or when "Refresh now" is pressed;
  * a GitHub Action (.github/workflows/refresh.yml) refreshes the saved snapshot every weekday.
"""

from __future__ import annotations

import datetime as dt
import time
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data_pipeline as dp

REFRESH_TTL = 3600  # seconds between automatic re-fetches
TORONTO = ZoneInfo("America/Toronto")
COLORS = {"blue": "#1f77b4", "red": "#d62728", "green": "#2ca02c", "grey": "#7f7f7f", "orange": "#ff7f0e"}


# --------------------------------------------------------------------------
# Data loading (live fetch, cached; falls back to the saved snapshot per series)
# --------------------------------------------------------------------------
@st.cache_data(ttl=REFRESH_TTL, show_spinner="Fetching the latest data…")
def load_data(nonce: int):
    frames, meta = dp.refresh_all()
    return frames, meta, time.time()


def fmt_obs(spec: dict, ts: pd.Timestamp) -> str:
    return ts.strftime("%B %Y") if spec["frequency"].startswith("Monthly") else ts.strftime("%d %b %Y")


def fmt_refresh(iso: str | None) -> str:
    if not iso:
        return "never"
    t = dt.datetime.fromisoformat(iso)
    return f"{t:%Y-%m-%d %H:%M} UTC ({t.astimezone(TORONTO):%H:%M} Toronto)"


def last(df: pd.DataFrame) -> tuple[pd.Timestamp, float]:
    return df["date"].iloc[-1], float(df["value"].iloc[-1])


def value_months_ago(df: pd.DataFrame, months: int = 12) -> float | None:
    target = df["date"].iloc[-1] - pd.DateOffset(months=months)
    prior = df[df["date"] <= target]
    return float(prior["value"].iloc[-1]) if not prior.empty else None


# --------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------
def base_fig(ytitle: str, legend: bool = False) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        height=340, margin=dict(l=10, r=10, t=10, b=10), hovermode="x unified",
        yaxis_title=ytitle, showlegend=legend,
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0),
    )
    return fig


def add_line(fig, df, name, color, step=False):
    fig.add_trace(go.Scatter(x=df["date"], y=df["value"], name=name, mode="lines",
                             line=dict(color=color, width=2, shape="hv" if step else "linear")))


def show_caption(spec, df, meta):
    e = meta["series"].get(spec["key"], {})
    latest = fmt_obs(spec, df["date"].iloc[-1])
    released = ""
    if "release" in df.columns and pd.notna(df["release"].iloc[-1]):
        released = f" · **Released:** {str(df['release'].iloc[-1]).replace('T', ' ')} (Eastern)"
    st.caption(
        f"**Units:** {spec['units']} · **Frequency:** {spec['frequency']} · "
        f"**Source:** [{spec['source']}]({spec['url']}) · **Latest observation:** {latest}{released} · "
        f"**Last successful refresh:** {fmt_refresh(e.get('last_success_utc'))}"
    )
    if e.get("error"):
        st.warning(f"{spec['key']}: the latest refresh attempt failed ({e['error']}). Showing previously saved data.")
    age = dp.staleness(e)
    if age is not None and age > spec["max_age_days"]:
        st.warning(f"{spec['label']}: latest observation is {age} days old; the source may not have published yet.")


# --------------------------------------------------------------------------
# App
# --------------------------------------------------------------------------
def main() -> None:
    st.set_page_config(page_title="Canada Economic Monitor", layout="wide")
    st.title("🇨🇦 Canada Economic Monitor")
    st.markdown(
        "**Question:** Is Canada's economy slowing while inflation returns to the Bank of Canada's 2% target, "
        "and how are the policy rate, bond yields and the exchange rate responding?"
    )

    if "nonce" not in st.session_state:
        st.session_state["nonce"] = 0

    with st.sidebar:
        st.header("Controls")
        if st.button("🔄 Refresh now"):
            st.session_state["nonce"] += 1
        start_year = st.slider("Chart start year", 2000, dt.date.today().year - 1, 2015,
                               help="Longer samples give context (2008-09, 2015, 2020, 2022 rate cycle).")
        gdp_view = st.radio("GDP chart", ["Year-over-year growth (%)", "Index (Feb 2020 = 100)"])
        fx_view = st.radio("Exchange-rate quote", ["CAD per 1 USD (Bank of Canada convention)", "USD per 1 CAD"])
        st.caption("Data are re-fetched automatically at most once an hour, and a scheduled job refreshes the "
                   "saved snapshot every weekday.")

    frames, meta, loaded_at = load_data(st.session_state["nonce"])
    st.session_state["loaded_at"] = loaded_at

    @st.fragment(run_every="30m")
    def keep_fresh():
        # A page left open re-runs, which triggers a re-fetch once the hourly cache has expired.
        if time.time() - st.session_state.get("loaded_at", time.time()) > REFRESH_TTL:
            st.rerun()

    keep_fresh()

    start = pd.Timestamp(year=start_year, month=1, day=1)
    missing = [s["key"] for s in dp.SERIES if s["key"] not in frames]
    if missing:
        st.error("No data available yet for: " + ", ".join(missing))

    # ---- Refresh status (separate from latest observation dates) ------------
    successes = [e.get("last_success_utc") for e in meta["series"].values() if e.get("last_success_utc")]
    newest_obs = max((fr["date"].iloc[-1] for fr in frames.values()), default=None)
    c1, c2, c3 = st.columns(3)
    c1.metric("Last successful refresh (oldest series)", fmt_refresh(min(successes)) if successes else "never")
    c2.metric("Last refresh attempt", fmt_refresh(meta.get("generated_utc")))
    c3.metric("Most recent observation (any series)", newest_obs.strftime("%d %b %Y") if newest_obs is not None else "n/a")
    probs = dp.problems(meta)
    if probs:
        with st.expander(f"⚠ {len(probs)} data issue(s)"):
            for p in probs:
                st.write("• " + p)

    # ---- Key readings -------------------------------------------------------
    if {"cpi", "unemp", "policy", "y10", "gdp"} <= frames.keys():
        cpi_y = dp.yoy_pct(frames["cpi"])
        gdp_y = dp.yoy_pct(frames["gdp"])
        d_cpi, v_cpi = last(cpi_y)
        d_un, v_un = last(frames["unemp"])
        d_po, v_po = last(frames["policy"])
        d_y, v_y = last(frames["y10"])
        d_g, v_g = last(gdp_y)
        un_prev = value_months_ago(frames["unemp"], 12)
        band = "below" if v_cpi < 1 else "above" if v_cpi > 3 else "within"
        k = st.columns(5)
        k[0].metric(f"CPI inflation, y/y ({d_cpi:%b %Y})", f"{v_cpi:.1f}%", help="Target 2%; control range 1–3%")
        k[1].metric(f"Real GDP, y/y ({d_g:%b %Y})", f"{v_g:.1f}%")
        k[2].metric(f"Unemployment ({d_un:%b %Y})", f"{v_un:.1f}%",
                    delta=None if un_prev is None else f"{v_un - un_prev:+.1f} pp vs year ago", delta_color="inverse")
        k[3].metric(f"Policy rate ({d_po:%d %b %Y})", f"{v_po:.2f}%")
        k[4].metric(f"10-year yield ({d_y:%d %b %Y})", f"{v_y:.2f}%", delta=f"{v_y - v_po:+.2f} pp vs policy rate",
                    delta_color="off")
        st.info(
            f"CPI inflation is **{v_cpi:.1f}%**, {band} the Bank of Canada's 1–3% control range; "
            f"real GDP is **{v_g:+.1f}%** over a year earlier; unemployment is **{v_un:.1f}%**. "
            f"The policy rate is {v_po:.2f}% and the 10-year yield is {v_y:.2f}% "
            f"({'above' if v_y > v_po else 'below'} the policy rate)."
        )

    # ---- Charts -------------------------------------------------------------
    def section(key, title):
        st.subheader(title)
        return dp.SPEC[key]

    left, right = st.columns(2)

    with left:
        if "cpi" in frames:
            spec = section("cpi", "1. Inflation")
            fig = base_fig("Percent, year-over-year", legend=True)
            fig.add_hrect(y0=1, y1=3, fillcolor=COLORS["green"], opacity=0.08, line_width=0)
            fig.add_hline(y=2, line_dash="dot", line_color=COLORS["green"], annotation_text="2% target")
            add_line(fig, dp.yoy_pct(frames["cpi"]).query("date >= @start"), "CPI all-items", COLORS["blue"])
            if "cpi_trim" in frames:
                add_line(fig, frames["cpi_trim"].query("date >= @start"), "CPI-trim (core)", COLORS["orange"])
            st.plotly_chart(fig, use_container_width=True)
            show_caption(spec, frames["cpi"], meta)
            st.caption("Transformation: CPI inflation = 100 × (CPI_t / CPI_{t−12} − 1), computed from the index level. "
                       "CPI-trim is published by the Bank of Canada as a y/y % rate (optional series).")
            if "cpi_trim" in frames:
                show_caption(dp.SPEC["cpi_trim"], frames["cpi_trim"], meta)

    with right:
        if "gdp" in frames:
            spec = section("gdp", "2. Real GDP")
            if gdp_view.startswith("Year"):
                d = dp.yoy_pct(frames["gdp"]).query("date >= @start")
                fig = base_fig("Percent, year-over-year")
                fig.add_trace(go.Bar(x=d["date"], y=d["value"], marker_color=COLORS["blue"], name="Real GDP y/y"))
                note = "Transformation: y/y growth = 100 × (GDP_t / GDP_{t−12} − 1) on the seasonally adjusted level."
            else:
                d = dp.rebase(frames["gdp"], "2020-02-01").query("date >= @start")
                fig = base_fig("Index, Feb 2020 = 100")
                add_line(fig, d, "Real GDP index", COLORS["blue"])
                fig.add_hline(y=100, line_dash="dot", line_color=COLORS["grey"])
                note = "Transformation: rebased so February 2020 (pre-pandemic) = 100."
            st.plotly_chart(fig, use_container_width=True)
            show_caption(spec, frames["gdp"], meta)
            st.caption(note)

    left, right = st.columns(2)
    with left:
        if "unemp" in frames:
            spec = section("unemp", "3. Labour market")
            fig = base_fig("Percent")
            add_line(fig, frames["unemp"].query("date >= @start"), "Unemployment rate", COLORS["red"])
            st.plotly_chart(fig, use_container_width=True)
            show_caption(spec, frames["unemp"], meta)
            st.caption("No transformation: published rate (seasonally adjusted).")

    with right:
        if "policy" in frames:
            spec = section("policy", "4. Monetary policy")
            fig = base_fig("Percent per year")
            add_line(fig, frames["policy"].query("date >= @start"), "Overnight rate target", COLORS["blue"], step=True)
            st.plotly_chart(fig, use_container_width=True)
            show_caption(spec, frames["policy"], meta)
            st.caption("No transformation: the target is constant between announcements, so it is drawn as steps.")

    left, right = st.columns(2)
    with left:
        if "y10" in frames:
            spec = section("y10", "5. Long-term interest rate")
            fig = base_fig("Percent per year", legend=True)
            add_line(fig, frames["y10"].query("date >= @start"), "10-year yield", COLORS["blue"])
            if "policy" in frames:
                add_line(fig, frames["policy"].query("date >= @start"), "Policy rate", COLORS["grey"], step=True)
            st.plotly_chart(fig, use_container_width=True)
            show_caption(spec, frames["y10"], meta)
            st.caption("No transformation. The policy rate is shown for reference; the gap is the yield curve slope "
                       "versus the policy rate.")

    with right:
        if "fx" in frames:
            spec = section("fx", "6. Exchange rate")
            inv = fx_view.startswith("USD")
            d = dp.invert(frames["fx"]) if inv else frames["fx"]
            fig = base_fig("USD per 1 CAD" if inv else "CAD per 1 USD")
            add_line(fig, d.query("date >= @start"), "USD per CAD" if inv else "CAD per USD", COLORS["blue"])
            st.plotly_chart(fig, use_container_width=True)
            show_caption(spec, frames["fx"], meta)
            st.caption(
                "Quotation: the Bank of Canada publishes **CAD per 1 USD** (a higher value means a weaker Canadian "
                "dollar). The alternative view is its inverse, USD per 1 CAD (a higher value means a stronger CAD)."
            )

    # ---- Catalogue ----------------------------------------------------------
    st.subheader("Data catalogue and refresh log")
    rows = []
    for s in dp.SERIES:
        e = meta["series"].get(s["key"], {})
        rows.append({
            "Indicator": s["label"], "Series ID": s["id"], "Units": s["units"], "Frequency": s["frequency"],
            "Latest observation": e.get("latest_obs", "–"),
            "Last successful refresh (UTC)": (e.get("last_success_utc") or "–").replace("T", " ")[:19],
            "Status": "error: " + e["error"][:80] if e.get("error") else "OK",
            "Source title (from API)": e.get("title", ""),
        })
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.caption("“Latest observation” is the reference period of the newest data point. “Last successful refresh” is "
               "when this app last retrieved that series without error. They differ: the source may publish "
               "new data days or weeks after the period it describes.")

    with st.expander("Methods and conventions"):
        st.markdown(
            """
- **Sample:** data from 2000 are fetched; charts start at the year chosen in the sidebar (default 2015), which includes
  the 2015 oil shock, the 2020 pandemic and the 2022–23 tightening cycle.
- **Monthly series** (CPI, GDP, unemployment) are dated by reference month and published with a lag; **daily series**
  (policy rate, yield, exchange rate) are dated by business day.
- **Inflation target:** 2% midpoint of the Bank of Canada's 1–3% control range (shaded).
- **Exchange rate:** CAD per 1 USD, daily average rate from the Bank of Canada; the inverse is computed as 1/x.
- **Seasonal adjustment:** GDP and unemployment are seasonally adjusted by Statistics Canada; CPI is not, so
  year-over-year changes are used.
- **Refresh:** app cache (1 hour) plus a scheduled GitHub Action each weekday; failed series keep their last saved data
  and are flagged.
"""
        )


if __name__ == "__main__":
    main()
