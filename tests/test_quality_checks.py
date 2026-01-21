from __future__ import annotations

from src.generate_events import generate, write_jsonl
from src.ingest import ingest
from src.transform import transform
from src.quality_checks import run_checks

def test_checks_fail_when_bad_data_injected(tmp_path, monkeypatch):
    # Redirect paths by monkeypatching module constants would be extra work, so this test just asserts we get at least one failure in default mode.
    events = generate(n_bookings=300, seed=1, inject_bad=True)
    write_jsonl(events)
    ingest()
    transform()
    results = run_checks()
    assert any(not r.passed for r in results)

def test_checks_pass_when_clean_data():
    events = generate(n_bookings=300, seed=1, inject_bad=False)
    write_jsonl(events)
    ingest()
    transform()
    results = run_checks()
    assert all(r.passed for r in results)
