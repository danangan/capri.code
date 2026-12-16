"""Prints a read-only query's rows as JSON. It's for the verify-capri skill's `v db`,
and isn't part of the app.

    python -m capri.dbquery <database> <sql>
"""

import json
import sys
from pathlib import Path

from capri.core.db.engine import connect


def query(path: Path, sql: str) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(f"{path} doesn't exist")
    conn = connect(path, read_only=True)
    try:
        cursor = conn.execute(sql)
        columns = [column[0] for column in cursor.description or ()]
        return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
    finally:
        conn.close()


def main(args: list[str]) -> int:
    if len(args) != 2:
        print("usage: dbquery <database> <sql>", file=sys.stderr)
        return 2
    try:
        rows = query(Path(args[0]), args[1])
    except Exception as e:  # noqa: BLE001
        print(e, file=sys.stderr)
        return 1
    print(json.dumps(rows, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
