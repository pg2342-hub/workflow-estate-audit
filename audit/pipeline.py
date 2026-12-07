from __future__ import annotations

import gzip
import json
from pathlib import Path

from audit.checks import check


def load(path: Path) -> list[dict]:
    op = gzip.open if str(path).endswith(".gz") else open
    with op(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def run_checks(data: Path, out: Path) -> None:
    rows = load(data)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(
                json.dumps({"id": r["id"], **check(r["workflow"])}, sort_keys=True)
                + "\n"
            )
    print(f"checked {len(rows)} workflows -> {out}")
