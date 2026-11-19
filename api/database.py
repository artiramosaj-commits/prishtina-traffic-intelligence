from __future__ import annotations

import os


def connect():
    """Create a short-lived PostgreSQL connection using Docker Compose env vars."""
    try:
        import psycopg
        from psycopg.rows import tuple_row
    except ImportError as exc:  # pragma: no cover - exercised in the API image
        raise RuntimeError("psycopg is not installed; rebuild the API Docker image") from exc

    return psycopg.connect(
        host=os.getenv("PGHOST", "postgis"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "prishtina_traffic"),
        user=os.getenv("POSTGRES_USER", "traffic_dev"),
        password=os.getenv("POSTGRES_PASSWORD", "traffic_dev_change_me"),
        connect_timeout=5,
        row_factory=tuple_row,
    )

