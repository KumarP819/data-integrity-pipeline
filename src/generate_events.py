from __future__ import annotations

import json
import random
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from contracts.event_contracts import VALID_CURRENCIES

OUT_PATH = Path("data/raw/events.jsonl")

@dataclass
class Event:
    event_id: str
    ts: str
    user_id: str
    event_type: str
    payload: Dict[str, Any]

def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()

def _rand_user() -> str:
    return f"u_{random.randint(1, 5000):05d}"

def _rand_booking() -> str:
    return f"b_{random.randint(1, 20000):06d}"

def _money_triplet(base: int) -> Dict[str, int]:
    discount = random.choice([0, int(base * 0.05), int(base * 0.10), int(base * 0.15)])
    final = base - discount
    return {"base_price_cents": base, "discount_cents": discount, "final_price_cents": final}

def generate(n_bookings: int = 2000, seed: int = 7, inject_bad: bool = True) -> List[Event]:
    random.seed(seed)
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=14)

    events: List[Event] = []
    booking_states: Dict[str, str] = {}  # booking_id -> state
    booking_prices: Dict[str, Dict[str, Any]] = {}  # booking_id -> money info

    for _ in range(n_bookings):
        user_id = _rand_user()
        booking_id = _rand_booking()

        created_ts = start + timedelta(minutes=random.randint(0, 14 * 24 * 60))
        base = random.randint(8000, 90000)  # $80 - $900
        money = _money_triplet(base)
        currency = random.choice(tuple(VALID_CURRENCIES))

        # booking_created
        e_created = Event(
            event_id=str(uuid.uuid4()),
            ts=_iso(created_ts),
            user_id=user_id,
            event_type="booking_created",
            payload={"booking_id": booking_id, **money, "currency": currency},
        )
        events.append(e_created)
        booking_states[booking_id] = "CREATED"
        booking_prices[booking_id] = {**money, "currency": currency}

        # decide confirm/cancel
        next_ts = created_ts + timedelta(minutes=random.randint(5, 240))
        if random.random() < 0.75:
            # confirmed
            events.append(Event(
                event_id=str(uuid.uuid4()),
                ts=_iso(next_ts),
                user_id=user_id,
                event_type="booking_confirmed",
                payload={"booking_id": booking_id},
            ))
            booking_states[booking_id] = "CONFIRMED"

            # maybe cancel later
            if random.random() < 0.10:
                cancel_ts = next_ts + timedelta(hours=random.randint(1, 72))
                events.append(Event(
                    event_id=str(uuid.uuid4()),
                    ts=_iso(cancel_ts),
                    user_id=user_id,
                    event_type="booking_cancelled",
                    payload={"booking_id": booking_id, "cancel_reason": random.choice(["price", "plans_change", "other"])},
                ))
                booking_states[booking_id] = "CANCELLED"
        else:
            # cancelled directly
            events.append(Event(
                event_id=str(uuid.uuid4()),
                ts=_iso(next_ts),
                user_id=user_id,
                event_type="booking_cancelled",
                payload={"booking_id": booking_id, "cancel_reason": random.choice(["price", "plans_change", "other"])},
            ))
            booking_states[booking_id] = "CANCELLED"

        # refund logic: only if cancelled (most of the time)
        if booking_states[booking_id] == "CANCELLED" and random.random() < 0.70:
            refund_ts = datetime.fromisoformat(events[-1].ts) + timedelta(hours=random.randint(1, 96))
            refund_cents = booking_prices[booking_id]["final_price_cents"]
            events.append(Event(
                event_id=str(uuid.uuid4()),
                ts=_iso(refund_ts),
                user_id=user_id,
                event_type="refund_issued",
                payload={"booking_id": booking_id, "refund_cents": refund_cents, "refund_method": random.choice(["card", "ach"])},
            ))

    # Inject a few realistic breakages to prove detection works
    if inject_bad and events:
        # 1) Duplicate event_id
        events[5].event_id = events[4].event_id

        # 2) Refund without a cancellation (pick a confirmed booking and refund it)
        # Find a confirmed booking
        confirmed_booking: Optional[str] = None
        for e in events:
            if e.event_type == "booking_confirmed":
                confirmed_booking = e.payload["booking_id"]
                break
        if confirmed_booking:
            ts = datetime.now(timezone.utc).isoformat()
            events.append(Event(
                event_id=str(uuid.uuid4()),
                ts=ts,
                user_id=_rand_user(),
                event_type="refund_issued",
                payload={"booking_id": confirmed_booking, "refund_cents": 12345, "refund_method": "card"},
            ))

        # 3) Price mismatch: final != base - discount
        for e in events:
            if e.event_type == "booking_created":
                e.payload["final_price_cents"] = e.payload["final_price_cents"] + 250  # break arithmetic
                break

        # 4) Missing required payload key
        for e in events:
            if e.event_type == "booking_cancelled":
                e.payload.pop("cancel_reason", None)
                break

    # shuffle like real event streams
    random.shuffle(events)
    return events

def write_jsonl(events: List[Event], out_path: Path = OUT_PATH) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(asdict(e)) + "\n")

if __name__ == "__main__":
    evts = generate()
    write_jsonl(evts)
    print(f"Wrote {len(evts)} events to {OUT_PATH}")
