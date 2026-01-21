from __future__ import annotations

from typing import List
from rich.console import Console
from rich.table import Table

from src.quality_checks import CheckResult

def print_report(results: List[CheckResult]) -> bool:
    console = Console()
    table = Table(title="Data Integrity Report (Booking + Refund)")

    table.add_column("Check", style="bold")
    table.add_column("Status")
    table.add_column("Details")

    all_passed = True
    for r in results:
        status = "✅ PASS" if r.passed else "❌ FAIL"
        if not r.passed:
            all_passed = False
        table.add_row(r.name, status, r.details or "")

    console.print(table)
    return all_passed
