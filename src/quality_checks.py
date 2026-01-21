from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

import duckdb
from src.artifacts import reset_artifacts, add_artifact


from contracts.event_contracts import EVENT_TYPES, REQUIRED_PAYLOAD_KEYS, VALID_CURRENCIES

DB_PATH = Path("data/processed/warehouse.duckdb")

@dataclass
class CheckResult:
    name: str
    passed: bool
    details: str = ""

def _count(con: duckdb.DuckDBPyConnection, q: str, params=None) -> int:
    res = con.execute(q, params or []).fetchone()
    return int(res[0]) if res else 0

def run_checks(db_path: Path = DB_PATH) -> List[CheckResult]:
    con = duckdb.connect(str(db_path))
    reset_artifacts(con)
    results: List[CheckResult] = []

    # 1) event_id uniqueness
    dupes = _count(con, """
      SELECT count(*) FROM (
        SELECT event_id FROM raw_events GROUP BY event_id HAVING count(*) > 1
      );
    """)
    if dupes > 0:
        sample = con.execute("""
          SELECT event_id, count(*) AS n
          FROM raw_events
          GROUP BY event_id
          HAVING count(*) > 1
          ORDER BY n DESC
          LIMIT 5;
        """).fetchall()
        add_artifact(con, "event_id_unique", "dupe_event_ids", [
            {"event_id": r[0], "count": r[1]} for r in sample
        ])

    results.append(CheckResult(
        name="event_id_unique",
        passed=(dupes == 0),
        details=f"duplicate_event_ids={dupes}"
    ))

    # 2) valid event types only
    bad_types = _count(con, """
      SELECT count(*) FROM raw_events WHERE event_type NOT IN ({});
    """.format(",".join([f"'{t}'" for t in EVENT_TYPES])))
    results.append(CheckResult(
        name="event_type_valid",
        passed=(bad_types == 0),
        details=f"invalid_event_types={bad_types}"
    ))

    # 3) required fields present per event_type (payload)
    # We do this with simple JSON key existence checks
    missing_total = 0
    for etype, keys in REQUIRED_PAYLOAD_KEYS.items():
        for k in keys:
            missing = _count(con, """
              SELECT count(*) FROM raw_events
              WHERE event_type = ?
                AND (payload->>? IS NULL);
            """, [etype, k])
            missing_total += missing

    results.append(CheckResult(
        name="required_payload_keys_present",
        passed=(missing_total == 0),
        details=f"missing_required_payload_values={missing_total}"
    ))
    if missing_total > 0:
        # find up to 5 example rows with missing required keys (any type)
        sample = con.execute("""
          SELECT event_type, event_id, ts, payload
          FROM raw_events
          WHERE
            (event_type='booking_cancelled' AND payload.cancel_reason IS NULL)
            OR (event_type='booking_created' AND (payload.currency IS NULL OR payload.base_price_cents IS NULL OR payload.final_price_cents IS NULL OR payload.discount_cents IS NULL))
            OR (event_type='refund_issued' AND (payload.refund_cents IS NULL OR payload.refund_method IS NULL))
          LIMIT 5;
        """).fetchall()
        add_artifact(con, "required_payload_keys_present", "missing_payload_examples", [
            {"event_type": r[0], "event_id": r[1], "ts": str(r[2]), "payload": str(r[3])} for r in sample
        ])

    # 4) money arithmetic: final = base - discount for booking_created
    bad_money = _count(con, """
      SELECT count(*) FROM raw_events
      WHERE event_type='booking_created'
        AND (
          CAST(payload->>'final_price_cents' AS BIGINT)
          != CAST(payload->>'base_price_cents' AS BIGINT) - CAST(payload->>'discount_cents' AS BIGINT)
        );
    """)
    if bad_money > 0:
        sample = con.execute("""
          SELECT event_id, ts,
                 payload.base_price_cents AS base,
                 payload.discount_cents AS discount,
                 payload.final_price_cents AS final
          FROM raw_events
          WHERE event_type='booking_created'
            AND payload.final_price_cents != payload.base_price_cents - payload.discount_cents
          LIMIT 5;
        """).fetchall()
        add_artifact(con, "price_arithmetic_valid", "bad_money_examples", [
            {"event_id": r[0], "ts": str(r[1]), "base": r[2], "discount": r[3], "final": r[4]} for r in sample
        ])

    results.append(CheckResult(
        name="price_arithmetic_valid",
        passed=(bad_money == 0),
        details=f"bad_money_rows={bad_money}"
    ))

    # 5) valid currency for booking_created only
    bad_currency = _count(con, """
        SELECT count(*) FROM raw_events
        WHERE event_type = 'booking_created'
            AND (
                payload.currency IS NULL
                OR payload.currency NOT IN ({})
    );
    """.format(",".join([f"'{c}'" for c in VALID_CURRENCIES])))

    results.append(CheckResult(
        name="currency_valid",
        passed=(bad_currency == 0),
        details=f"bad_currency_rows={bad_currency}"
    ))

    # 6) refunds must reference existing booking_created
    missing_booking = _count(con, """
      SELECT count(*) FROM fct_refunds r
      LEFT JOIN fct_booking_created b USING (booking_id)
      WHERE b.booking_id IS NULL;
    """)
    results.append(CheckResult(
        name="refund_references_existing_booking",
        passed=(missing_booking == 0),
        details=f"refunds_missing_booking_created={missing_booking}"
    ))

    # 7) refunds only allowed if booking is cancelled (by latest state)
    refund_not_cancelled = _count(con, """
      SELECT count(*) FROM fct_refunds r
      JOIN mart_booking_state s USING (booking_id)
      WHERE s
      .latest_event_type != 'booking_cancelled';
    """)
    if refund_not_cancelled > 0:
        sample = con.execute("""
          SELECT r.booking_id, r.refund_ts, r.refund_cents,
                 s.latest_event_type, s.latest_ts
          FROM fct_refunds r
          JOIN mart_booking_state s USING (booking_id)
          WHERE s.latest_event_type != 'booking_cancelled'
          LIMIT 10;
        """).fetchall()
        add_artifact(con, "refund_only_after_cancellation", "refund_without_cancel_examples", [
            {"booking_id": r[0], "refund_ts": str(r[1]), "refund_cents": r[2], "latest_event": r[3], "latest_ts": str(r[4])}
            for r in sample
        ])

    results.append(CheckResult(
        name="refund_only_after_cancellation",
        passed=(refund_not_cancelled == 0),
        details=f"refunds_without_latest_cancel={refund_not_cancelled}"
    ))

    # 8) invalid booking state transitions (state machine enforcement)
    invalid_transitions = _count(con, """
        WITH ordered AS (
        SELECT
            booking_id,
            event_type,
            ts,
            lag(event_type) OVER (PARTITION BY booking_id ORDER BY ts) AS prev_event
        FROM fct_booking_events
        ),
        violations AS (
        SELECT *
        FROM ordered
        WHERE
            (prev_event = 'booking_cancelled' AND event_type IN ('booking_confirmed', 'booking_created'))
            OR (prev_event = 'booking_confirmed' AND event_type = 'booking_created')
        )
        SELECT count(*) FROM violations;
        """)

    results.append(CheckResult(
        name="booking_state_machine_valid",
        passed=(invalid_transitions == 0),
        details=f"invalid_state_transitions={invalid_transitions}"
    ))


    con.close()
    return results
