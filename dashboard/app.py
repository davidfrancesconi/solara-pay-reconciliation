import json
import pathlib

import pandas as pd
import plotly.express as px
import streamlit as st

# ---------------------------------------------------------------------------
# Page configuration
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Solara Pay — Reconciliation Anomaly Detector",
    page_icon="🔍",
    layout="wide",
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SEVERITY_COLORS = {
    "CRITICAL": "#d62728",
    "HIGH": "#ff7f0e",
    "MEDIUM": "#ffbb78",
    "LOW": "#2ca02c",
}
SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}

ANOMALY_TYPE_COLORS = {
    "DUPLICATE_SETTLEMENT": "#d62728",
    "AMOUNT_MISMATCH": "#ff7f0e",
    "TIMING_ANOMALY": "#ffbb78",
    "ORPHANED_SETTLEMENT": "#9467bd",
}

# Background colors for table styling
SEVERITY_BG = {
    "CRITICAL": "#ffcccc",
    "HIGH": "#ffe0cc",
    "MEDIUM": "#fff9cc",
    "LOW": "",
}

# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------
DATA_PATH = pathlib.Path(__file__).parent.parent / "output" / "anomalies.json"

if not DATA_PATH.exists():
    st.warning("Run the pipeline first: python run_pipeline.py")
    st.stop()

try:
    with DATA_PATH.open("r") as f:
        raw = json.load(f)
    df = pd.DataFrame(raw)
    if df.empty:
        st.warning("anomalies.json is empty — run the pipeline to generate data.")
        st.stop()
except Exception as exc:
    st.error(f"Failed to load anomalies.json: {exc}")
    st.stop()

# ---------------------------------------------------------------------------
# Data preparation
# ---------------------------------------------------------------------------
df["detected_at"] = pd.to_datetime(df["detected_at"])
df["amount_at_risk"] = pd.to_numeric(df["amount_at_risk"], errors="coerce").fillna(0.0)
df["severity_order"] = df["severity"].map(SEVERITY_ORDER).fillna(99)

total_records = len(df)
most_recent_run = df["detected_at"].max().strftime("%Y-%m-%d %H:%M:%S")

# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
st.title("🔍 Solara Pay — Reconciliation Anomaly Detector")
st.markdown(
    f"**Last pipeline run:** {most_recent_run} &nbsp;|&nbsp; "
    f"**Total records loaded:** {total_records:,}"
)

st.divider()

# ---------------------------------------------------------------------------
# Section 1: KPI Summary Row
# ---------------------------------------------------------------------------
total_anomalies = len(df)
total_at_risk = df["amount_at_risk"].sum()
merchants_affected = df["merchant_name"].dropna().nunique()
critical_alerts = int((df["severity"] == "CRITICAL").sum())

kpi1, kpi2, kpi3, kpi4 = st.columns(4)
kpi1.metric(label="Total Anomalies", value=f"{total_anomalies:,}")
kpi2.metric(label="$ Total at Risk", value=f"${total_at_risk:,.2f}")
kpi3.metric(label="Merchants Affected", value=f"{merchants_affected:,}")
kpi4.metric(label="Critical Alerts", value=f"{critical_alerts:,}")

st.divider()

# ---------------------------------------------------------------------------
# Root cause warning banner — only fires for the single worst processor,
# and only if it has 3+ more anomalies than the second highest.
# ---------------------------------------------------------------------------
if "processor" in df.columns:
    proc_counts = df["processor"].dropna().value_counts()
    if len(proc_counts) >= 1:
        top_count = proc_counts.iloc[0]
        second_count = proc_counts.iloc[1] if len(proc_counts) > 1 else 0
        if top_count - second_count >= 3:
            top_proc = proc_counts.index[0]
            st.error(
                f"⚠️ Possible processor bug: {top_count} anomalies from **{top_proc}** "
                f"in the last 14 days ({top_count - second_count} more than any other processor)"
            )

# ---------------------------------------------------------------------------
# Section 2: Top 10 Critical Anomalies Table
# ---------------------------------------------------------------------------
st.subheader("🚨 Top 10 Critical Anomalies")

top_df = (
    df[df["severity"].isin(["CRITICAL", "HIGH"])]
    .assign(severity_order=lambda x: x["severity"].map(SEVERITY_ORDER))
    .sort_values(["severity_order", "amount_at_risk"], ascending=[True, False])
    # Deduplicate: one row per transaction_id, keeping the highest severity occurrence
    .drop_duplicates(subset=["transaction_id"], keep="first")
    .head(10)
)

top_display = top_df[
    ["severity", "anomaly_type", "transaction_id", "merchant_name", "amount_at_risk", "description"]
].copy()
top_display.columns = ["Severity", "Type", "Transaction ID", "Merchant", "Amount at Risk", "Description"]
top_display["Amount at Risk"] = top_display["Amount at Risk"].apply(lambda v: f"${v:,.2f}")


def _style_severity_row(row):
    bg = SEVERITY_BG.get(row["Severity"], "")
    if bg:
        return [f"background-color: {bg}"] * len(row)
    return [""] * len(row)


styled_top = top_display.style.apply(_style_severity_row, axis=1)
st.dataframe(styled_top, use_container_width=True, hide_index=True)

st.divider()

# ---------------------------------------------------------------------------
# Section 3: Charts Row
# ---------------------------------------------------------------------------
st.subheader("📈 Trends & Distribution")

chart_left, chart_right = st.columns(2)

# Left: Anomalies Per Day (line chart)
with chart_left:
    df["date"] = df["detected_at"].dt.date
    daily_df = (
        df.groupby(["date", "anomaly_type"])
        .size()
        .reset_index(name="count")
    )
    daily_df["date"] = pd.to_datetime(daily_df["date"])

    fig_line = px.line(
        daily_df,
        x="date",
        y="count",
        color="anomaly_type",
        markers=True,
        title="Anomalies Detected Per Day",
        labels={"date": "Date", "count": "Anomaly Count", "anomaly_type": "Type"},
        color_discrete_map=ANOMALY_TYPE_COLORS,
    )
    fig_line.update_layout(
        legend_title_text="Anomaly Type",
        legend=dict(
            orientation="v",
            x=1.02,
            xanchor="left",
            y=1,
            yanchor="top",
            font=dict(size=11),
        ),
        margin=dict(r=200),  # make room for the legend
    )
    st.plotly_chart(fig_line, use_container_width=True)

# Right: Anomaly Type Distribution (pie chart)
with chart_right:
    type_counts = df.groupby("anomaly_type").size().reset_index(name="count")

    fig_pie = px.pie(
        type_counts,
        names="anomaly_type",
        values="count",
        title="Anomaly Type Distribution",
        color="anomaly_type",
        color_discrete_map=ANOMALY_TYPE_COLORS,
    )
    fig_pie.update_traces(textposition="inside", textinfo="percent+label")
    st.plotly_chart(fig_pie, use_container_width=True)

st.divider()

# ---------------------------------------------------------------------------
# Section 4: Full Anomaly Table with Filters
# ---------------------------------------------------------------------------
st.subheader("📋 All Anomalies")

# Sidebar filters
with st.sidebar:
    st.header("Filters")

    all_severities = sorted(df["severity"].dropna().unique().tolist(), key=lambda s: SEVERITY_ORDER.get(s, 99))
    selected_severities = st.multiselect(
        "Severity",
        options=all_severities,
        default=all_severities,
    )

    all_types = sorted(df["anomaly_type"].dropna().unique().tolist())
    selected_types = st.multiselect(
        "Anomaly Type",
        options=all_types,
        default=all_types,
    )

    all_merchants = sorted(df["merchant_name"].dropna().unique().tolist())
    selected_merchants = st.multiselect(
        "Merchant",
        options=all_merchants,
        default=all_merchants,
    )

# Apply filters — null merchant_name (orphaned settlements) always pass merchant filter
mask = (
    df["severity"].isin(selected_severities)
    & df["anomaly_type"].isin(selected_types)
    & (df["merchant_name"].isin(selected_merchants) | df["merchant_name"].isna())
)
filtered_df = df[mask].copy()

# Drop the helper columns and 'details' before display
display_cols = [c for c in filtered_df.columns if c not in ("details", "severity_order", "date")]
filtered_display = filtered_df[display_cols].reset_index(drop=True)

st.caption(f"Showing **{len(filtered_display):,}** of **{total_records:,}** anomalies")
st.dataframe(filtered_display, use_container_width=True, hide_index=True)

st.divider()

# ---------------------------------------------------------------------------
# Section 5: Merchant Risk Table
# ---------------------------------------------------------------------------
st.subheader("🏪 Merchant Risk Summary")

merchant_risk_raw = (
    df.groupby("merchant_name")
    .agg(
        anomaly_count=("anomaly_id", "count"),
        total_at_risk=("amount_at_risk", "sum"),
        critical_count=("severity", lambda s: (s == "CRITICAL").sum()),
        most_common_type=("anomaly_type", lambda s: s.mode().iloc[0] if not s.mode().empty else ""),
    )
    .reset_index()
    .sort_values("total_at_risk", ascending=False)
)

# Keep a numeric copy for styling, then format for display
merchant_risk_display = merchant_risk_raw.copy()
merchant_risk_display["total_at_risk_fmt"] = merchant_risk_display["total_at_risk"].apply(
    lambda v: f"${v:,.2f}"
)
merchant_risk_display = merchant_risk_display.drop(columns=["total_at_risk"]).rename(
    columns={
        "merchant_name": "Merchant",
        "anomaly_count": "Anomaly Count",
        "total_at_risk_fmt": "Total at Risk",
        "critical_count": "Critical Count",
        "most_common_type": "Most Common Type",
    }
)

def _style_risk_col(series):
    # Re-parse formatted strings back to floats for gradient computation
    numeric = series.str.replace(r"[$,]", "", regex=True).astype(float)
    max_val = numeric.max()
    if max_val == 0:
        return [""] * len(series)
    styles = []
    for val in numeric:
        intensity = val / max_val
        g = int(255 * (1 - intensity * 0.65))
        b = int(255 * (1 - intensity * 0.65))
        styles.append(f"background-color: rgb(255,{g},{b})")
    return styles

styled_merchant = merchant_risk_display.style.apply(_style_risk_col, subset=["Total at Risk"])
st.dataframe(styled_merchant, use_container_width=True, hide_index=True)
