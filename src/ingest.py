from __future__ import annotations

from pathlib import Path
import duckdb

RAW_EVENTS = Path("data/raw/events.jsonl")
DB_PATH = Path("data/processed/warehouse.duckdb")

def ingest(raw_path: Path = RAW_EVENTS, db_path: Path = DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))

    con.execute("DROP TABLE IF EXISTS raw_events;")
    con.execute(
        """
        CREATE TABLE raw_events AS
        SELECT
          event_id::VARCHAR AS event_id,
          ts::TIMESTAMP AS ts,
          user_id::VARCHAR AS user_id,
          event_type::VARCHAR AS event_type,
          payload AS payload
        FROM read_json_auto(?);
        """,
        [str(raw_path)],
    )

    con.execute("CREATE INDEX IF NOT EXISTS idx_raw_events_event_id ON raw_events(event_id);")
    # DuckDB can't index JSON extraction expressions like (payload->>'booking_id') directly here. That fucking sucks idk how I didn't know that.

    con.close()

if __name__ == "__main__":
    ingest()
    print(f"Ingested {RAW_EVENTS} into {DB_PATH}")
