from __future__ import annotations

from pathlib import Path
import duckdb

DB_PATH = Path("data/processed/warehouse.duckdb")

def transform(db_path: Path = DB_PATH) -> None:
    con = duckdb.connect(str(db_path))

    # Staging: extract booking_id
    con.execute("DROP VIEW IF EXISTS stg_events;")
    con.execute(
        """
        CREATE VIEW stg_events AS
        SELECT
          event_id,
          ts,
          user_id,
          event_type,
          payload,
          payload->>'booking_id' AS booking_id
        FROM raw_events;
        """
    )

    # Booking creation facts
    con.execute("DROP TABLE IF EXISTS fct_booking_created;")
    con.execute(
        """
        CREATE TABLE fct_booking_created AS
        SELECT
          booking_id,
          min(ts) AS created_ts,
          any_value(user_id) AS user_id,
          any_value(CAST(payload->>'base_price_cents' AS BIGINT)) AS base_price_cents,
          any_value(CAST(payload->>'discount_cents' AS BIGINT)) AS discount_cents,
          any_value(CAST(payload->>'final_price_cents' AS BIGINT)) AS final_price_cents,
          any_value(payload->>'currency') AS currency
        FROM stg_events
        WHERE event_type = 'booking_created'
        GROUP BY booking_id;
        """
    )

    # Booking status timeline
    con.execute("DROP TABLE IF EXISTS fct_booking_events;")
    con.execute(
        """
        CREATE TABLE fct_booking_events AS
        SELECT
          booking_id,
          ts,
          event_type
        FROM stg_events
        WHERE event_type IN ('booking_created','booking_confirmed','booking_cancelled')
          AND booking_id IS NOT NULL;
        """
    )

    # Refund facts
    con.execute("DROP TABLE IF EXISTS fct_refunds;")
    con.execute(
        """
        CREATE TABLE fct_refunds AS
        SELECT
          booking_id,
          ts AS refund_ts,
          CAST(payload->>'refund_cents' AS BIGINT) AS refund_cents,
          payload->>'refund_method' AS refund_method
        FROM stg_events
        WHERE event_type = 'refund_issued'
          AND booking_id IS NOT NULL;
        """
    )

    # Convenience mart: current booking state (latest event)
    con.execute("DROP TABLE IF EXISTS mart_booking_state;")
    con.execute(
        """
        CREATE TABLE mart_booking_state AS
        WITH ranked AS (
          SELECT
            booking_id,
            event_type,
            ts,
            row_number() OVER (PARTITION BY booking_id ORDER BY ts DESC) AS rn
          FROM fct_booking_events
        )
        SELECT booking_id, event_type AS latest_event_type, ts AS latest_ts
        FROM ranked
        WHERE rn = 1;
        """
    )

    con.close()

if __name__ == "__main__":
    transform()
    print(f"Transformed tables in {DB_PATH}")
