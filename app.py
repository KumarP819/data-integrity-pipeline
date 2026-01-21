from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

from src.run_pipeline import main as run_pipeline_main

DB_PATH = Path("data/processed/warehouse.duckdb")

st.set_page_config(page_title="Data Integrity Console", layout="wide")

st.title("Data Integrity Console")
st.caption("Synthetic Booking + Refund pipeline • DuckDB warehouse • Data quality & integrity checks")

colA, colB, colC = st.columns([1, 1, 2])
with colA:
    if st.button("Run pipeline (inject bad data)", use_container_width=True):
        # quick hack: run pipeline as-is (your run_pipeline inject_bad=True by default)
        code = run_pipeline_main()
        st.success(f"Pipeline finished (exit code {code}). Refresh sections below.")
with colB:
    st.info("Tip: set `inject_bad=False` in `src/run_pipeline.py` for a clean run demo.")

if not DB_PATH.exists():
    st.warning("No warehouse found yet. Click **Run pipeline** to generate data.")
    st.stop()

con = duckdb.connect(str(DB_PATH))

# --- Sidebar navigation ---
page = st.sidebar.radio("Navigation", ["Overview", "Events Explorer", "Checks", "Artifacts (Drill-down)"])

# Helper to load tables safely
def load_df(query: str) -> pd.DataFrame:
    return con.execute(query).df()

if page == "Overview":
    st.subheader("Overview")

    # basic counts
    counts = load_df("""
      SELECT
        sum(CASE WHEN event_type='booking_created' THEN 1 ELSE 0 END) AS booking_created,
        sum(CASE WHEN event_type='booking_confirmed' THEN 1 ELSE 0 END) AS booking_confirmed,
        sum(CASE WHEN event_type='booking_cancelled' THEN 1 ELSE 0 END) AS booking_cancelled,
        sum(CASE WHEN event_type='refund_issued' THEN 1 ELSE 0 END) AS refund_issued,
        count(*) AS total_events
      FROM raw_events;
    """)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("booking_created", int(counts["booking_created"][0]))
    c2.metric("booking_confirmed", int(counts["booking_confirmed"][0]))
    c3.metric("booking_cancelled", int(counts["booking_cancelled"][0]))
    c4.metric("refund_issued", int(counts["refund_issued"][0]))
    c5.metric("total_events", int(counts["total_events"][0]))

    st.divider()

    st.markdown("### Latest integrity status")
    # show your check results by re-running run_checks through the pipeline code path
    # (They’re already stored in artifacts table; but results are returned by quality_checks)
    # We'll read artifacts to infer which checks exist and show sample counts
    if "dq_artifacts" in con.execute("SHOW TABLES").df()["name"].tolist():
        art = load_df("SELECT check_name, artifact_type, length(artifact_json) AS bytes FROM dq_artifacts;")
        st.dataframe(art, use_container_width=True)
    else:
        st.write("No artdifacts table found yet (run pipeline once).")

    st.divider()

    st.markdown("### Sample marts")
    left, right = st.columns(2)
    with left:
        st.caption("mart_booking_state (sample)")
        st.dataframe(load_df("SELECT * FROM mart_booking_state LIMIT 15;"), use_container_width=True)
    with right:
        st.caption("fct_refunds (sample)")
        st.dataframe(load_df("SELECT * FROM fct_refunds LIMIT 15;"), use_container_width=True)

elif page == "Events Explorer":
    st.subheader("Events Explorer")

    etypes = load_df("SELECT DISTINCT event_type FROM raw_events ORDER BY 1;")["event_type"].tolist()
    chosen = st.multiselect("Event types", etypes, default=etypes)

    q = f"""
      SELECT event_id, ts, user_id, event_type,
             payload.booking_id AS booking_id,
             payload.base_price_cents AS base_price_cents,
             payload.discount_cents AS discount_cents,
             payload.final_price_cents AS final_price_cents,
             payload.currency AS currency,
             payload.cancel_reason AS cancel_reason,
             payload.refund_cents AS refund_cents,
             payload.refund_method AS refund_method
      FROM raw_events
      WHERE event_type IN ({",".join([f"'{x}'" for x in chosen])})
      ORDER BY ts DESC
      LIMIT 200;
    """
    df = load_df(q)
    st.dataframe(df, use_container_width=True)

    st.caption("Showing last 200 matching events (most recent first).")

elif page == "Checks":
    st.subheader("Checks")

    st.markdown("""
This console enforces **data contracts + business logic invariants** over an event-driven booking/refund pipeline.
Each check is designed to catch **silent data corruption** before it reaches downstream analytics or operational tooling.
""")

    checks = [
        ("event_id_unique", "No duplicate event_ids (prevents inflated metrics and double-counting)."),
        ("event_type_valid", "Only known event types are allowed (contract enforcement)."),
        ("required_payload_keys_present", "Required fields exist per event type (prevents broken joins/logic)."),
        ("price_arithmetic_valid", "final_price = base_price - discount (money correctness)."),
        ("currency_valid", "currency exists and is in allowed set (CAD/USD)."),
        ("refund_references_existing_booking", "refunds must reference an existing booking_created."),
        ("refund_only_after_cancellation", "refunds only allowed when the latest booking state is cancelled."),
    ]

    for name, desc in checks:
        with st.expander(f"{name}"):
            st.write(desc)
            if "dq_artifacts" in con.execute("SHOW TABLES").df()["name"].tolist():
                n = load_df(f"SELECT count(*) AS n FROM dq_artifacts WHERE check_name='{name}';")["n"][0]
                st.caption(f"Artifacts recorded: {int(n)} (drill down in Artifacts tab)")

elif page == "Artifacts (Drill-down)":
    st.subheader("Artifacts (Drill-down)")

    if "dq_artifacts" not in con.execute("SHOW TABLES").df()["name"].tolist():
        st.warning("No dq_artifacts table found. Run the pipeline first.")
        st.stop()

    names = load_df("SELECT DISTINCT check_name FROM dq_artifacts ORDER BY 1;")["check_name"].tolist()
    if not names:
        st.success("No artifacts recorded — likely a clean run. Set inject_bad=True to see failures.")
        st.stop()

    chosen_check = st.selectbox("Choose a check", names)
    rows = load_df(f"SELECT artifact_type, artifact_json FROM dq_artifacts WHERE check_name='{chosen_check}';")

    for i in range(len(rows)):
        artifact_type = rows.loc[i, "artifact_type"]
        payload = json.loads(rows.loc[i, "artifact_json"])
        st.markdown(f"### {artifact_type}")
        st.dataframe(pd.DataFrame(payload), use_container_width=True)

con.close()
