"""python -m audit <command>"""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser(prog="audit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="pull the newest public templates")
    f.add_argument("-n", type=int, default=1000)
    f.add_argument("--out", type=Path, default=Path("data/templates.jsonl.gz"))
    c = sub.add_parser("check", help="run the structural checks")
    c.add_argument("--data", type=Path, default=Path("data/templates.jsonl.gz"))
    c.add_argument("--out", type=Path, default=Path("results/checks.jsonl"))
    j = sub.add_parser("judge", help="Claude reads each workflow (Message Batches)")
    j.add_argument("--data", type=Path, default=Path("data/templates.jsonl.gz"))
    j.add_argument("--checks", type=Path, default=Path("results/checks.jsonl"))
    j.add_argument("--out", type=Path, default=Path("results/judgments.jsonl"))
    j.add_argument("--only", type=Path, help="file of ids to (re)judge")
    j.add_argument(
        "--limit", type=int, default=0, help="judge at most this many new workflows"
    )
    r = sub.add_parser(
        "report", help="combine checks and judgments into the estate report"
    )
    r.add_argument("--out", type=Path, default=Path("results"))
    lv = sub.add_parser(
        "live", help="audit a running n8n instance through its public API"
    )
    lv.add_argument("--base", default="http://localhost:5678")
    lv.add_argument("--out", type=Path, default=Path("results/live"))
    a = ap.parse_args()

    if a.cmd == "fetch":
        from audit.fetch import main as run

        run(a.n, a.out)
    elif a.cmd == "check":
        from audit.pipeline import run_checks

        run_checks(a.data, a.out)
    elif a.cmd == "judge":
        from audit.judge import run_batch

        run_batch(a.data, a.checks, a.out, a.only, a.limit)
    elif a.cmd == "report":
        from audit.report import build

        build(a.out)
    elif a.cmd == "live":
        from audit.live import run as live

        live(a.base, a.out)


if __name__ == "__main__":
    main()
