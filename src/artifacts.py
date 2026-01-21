from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import duckdb

DB_PATH = Path("data/processed/warehouse.duckdb")


def reset_artifacts(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("DROP TABLE IF EXISTS dq_artifacts;")
    con.execute(
        """
        CREATE TABLE dq_artifacts (
          check_name VARCHAR,
          artifact_type VARCHAR,
          artifact_json VARCHAR
        );
        """
    )


def add_artifact(
    con: duckdb.DuckDBPyConnection,
    check_name: str,
    artifact_type: str,
    rows: List[Dict[str, Any]],
) -> None:
    # store as json string
    payload = json.dumps(rows)
    con.execute(
        "INSERT INTO dq_artifacts VALUES (?, ?, ?);",
        [check_name, artifact_type, payload],
    )
