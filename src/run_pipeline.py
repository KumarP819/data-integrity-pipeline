from __future__ import annotations

import sys

from src.generate_events import generate, write_jsonl
from src.ingest import ingest
from src.transform import transform
from src.quality_checks import run_checks
from src.report import print_report

def main(inject_bad: bool = True) -> int:
    # Generate synthetic data with intentional failures ON by default
    events = generate(n_bookings=2000, seed=7, inject_bad=inject_bad)
    write_jsonl(events)

    ingest()
    transform()

    results = run_checks()
    ok = print_report(results)

    return 0 if ok else 2  # non-zero exit code signals failure

if __name__ == "__main__":
    raise SystemExit(main())

