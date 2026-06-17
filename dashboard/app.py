"""Streamlit dashboard for the trading bot.

Run with:  streamlit run dashboard/app.py
Requires the FastAPI server:  uvicorn app.api.main:app --port 8000
"""

import httpx
import pandas as pd
import plotly.express as px
import streamlit as st

API = "http://127.0.0.1:8000"

st.set_page_config(page_title="NSE Trading Bot", layout="wide")
st.title("📈 NSE Intraday Bot — Paper Trading")


def api_get(path: str):
    """Fetch one API endpoint, returning None on any failure.

    Args:
        path: Endpoint path beginning with "/".

    Returns:
        Decoded JSON payload, or None if the API is down / returned an error.
    """
    try:
        resp = httpx.get(f"{API}{path}", timeout=10)
        return resp.json() if resp.status_code == 200 else None
    except httpx.HTTPError:
        return None


state = api_get("/positions")
tab_live, tab_backtests, tab_config = st.tabs(["Live Paper Session", "Backtests", "Config"])

with tab_live:
    if state is None:
        st.info("No paper session data. Start the API (`uvicorn app.api.main:app`) and run `python scripts/run_paper.py`.")
    else:
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Equity", f"₹{state['equity']:,.0f}")
        col2.metric("Cash", f"₹{state['cash']:,.0f}")
        col3.metric("Day P&L", f"₹{state['day_pnl']:,.2f}")
        col4.metric("Kill switch", "TRIPPED ⚠️" if state["halted"] else "Armed ✅")

        equity_rows = api_get("/equity-curve") or []
        if equity_rows:
            eq = pd.DataFrame(equity_rows)
            st.plotly_chart(px.line(eq, x="ts", y="equity", title="Equity curve"), use_container_width=True)

        st.subheader("Open positions")
        if state["positions"]:
            st.dataframe(pd.DataFrame(state["positions"]), use_container_width=True)
        else:
            st.caption("Flat — no open positions.")

        st.subheader("Trade journal")
        trade_rows = api_get("/trades") or []
        if trade_rows:
            st.dataframe(pd.DataFrame(trade_rows), use_container_width=True)
        else:
            st.caption("No closed trades yet.")

with tab_backtests:
    runs = api_get("/backtests") or []
    if not runs:
        st.info("No backtests saved. Run `python scripts/run_backtest.py` first.")
    else:
        summary = pd.DataFrame([{"run_id": r["run_id"], **r["metrics"]} for r in runs])
        st.dataframe(summary, use_container_width=True)
        run_id = st.selectbox("Inspect run", summary["run_id"])
        eq_rows = api_get(f"/backtests/{run_id}/equity") or []
        if eq_rows:
            eq = pd.DataFrame(eq_rows)
            st.plotly_chart(
                px.line(eq, x="ts", y="equity", title=f"Equity curve — {run_id}"),
                use_container_width=True,
            )
        bt_trades = api_get(f"/backtests/{run_id}/trades") or []
        if bt_trades:
            st.dataframe(pd.DataFrame(bt_trades), use_container_width=True)

with tab_config:
    config = api_get("/strategies")
    if config:
        st.subheader("Risk settings")
        st.json(config["risk"])
        st.subheader("Instrument universe & strategy assignment")
        st.dataframe(
            pd.DataFrame.from_dict(config["instruments"], orient="index"),
            use_container_width=True,
        )
