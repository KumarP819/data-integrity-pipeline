from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, List, Set

EVENT_TYPES = {
    "booking_created",
    "booking_confirmed",
    "booking_cancelled",
    "refund_issued",
}

# Minimal required keys per event_type in the payload
REQUIRED_PAYLOAD_KEYS: Dict[str, Set[str]] = {
    "booking_created": {"booking_id", "base_price_cents", "discount_cents", "final_price_cents", "currency"},
    "booking_confirmed": {"booking_id"},
    "booking_cancelled": {"booking_id", "cancel_reason"},
    "refund_issued": {"booking_id", "refund_cents", "refund_method"},
}

# Allowed state transitions for a booking
ALLOWED_TRANSITIONS: Dict[str, Set[str]] = {
    "CREATED": {"CONFIRMED", "CANCELLED"},
    "CONFIRMED": {"CANCELLED"},
    "CANCELLED": set(),
}

VALID_CURRENCIES = {"CAD", "USD"}
