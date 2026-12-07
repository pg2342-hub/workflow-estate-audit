"""Audit a running n8n instance through its public REST API.

Needs an API key (Settings > n8n API) in N8N_API_KEY. Reads every workflow and the recent
executions, runs the same structural checks as the library audit, and writes an estate
view: what is active, what failed recently, and what to fix before it scales.
"""

from __future__ import annotations

import json
import os
import urllib.request
from collections import Counter
from pathlib import Path

from audit.checks import check


def _get(base: str, path: str, key: str) -> dict:
    req = urllib.request.Request(
        base.rstrip("/") + path,
        headers={"X-N8N-API-KEY": key, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def _all(base: str, path: str, key: str) -> list[dict]:
    out, cursor = [], None
    while True:
        sep = "&" if "?" in path else "?"
        d = _get(
            base, f"{path}{sep}limit=100" + (f"&cursor={cursor}" if cursor else ""), key
        )
        out += d.get("data", [])
        cursor = d.get("nextCursor")
        if not cursor:
            return out


def live_rules(wf: dict, chk: dict, runs: Counter) -> list[str]:
    """Code-only findings for a live estate (no model call)."""
    f = []
    if chk["open_triggers"]:
        f.append("Public trigger with no authentication")
    if chk["secrets_in_params"]:
        f.append("Key typed into a node instead of the credential store")
    if chk["agent_unattended_actions"]:
        acts = sorted({a["action"] for a in chk["agent_unattended_actions"]})
        f.append("AI agent can act with no approval step: " + ", ".join(acts))
    if not chk["error_path"]:
        f.append("No error workflow or error branch")
    if (
        wf.get("active")
        and runs.get("error", 0)
        and runs["error"] >= runs.get("success", 0)
    ):
        f.append(
            f"Failing more often than not ({runs['error']} errors, {runs.get('success', 0)} successes)"
        )
    if not chk["documented"]:
        f.append("No notes on the canvas")
    return f


def run(base: str, out: Path) -> dict:
    key = os.environ["N8N_API_KEY"]
    # The digest workflow audits the instance it lives in; it leaves itself out, so this does too.
    wfs = [
        w
        for w in _all(base, "/api/v1/workflows", key)
        if w.get("name") != "Weekly estate digest"
    ]
    execs = _all(base, "/api/v1/executions?includeData=false", key)
    by_wf: dict[str, Counter] = {}
    for e in execs:
        by_wf.setdefault(str(e.get("workflowId")), Counter())[
            e.get("status", "unknown")
        ] += 1
    rows = []
    for wf in wfs:
        chk = check(wf)
        runs = by_wf.get(str(wf["id"]), Counter())
        findings = live_rules(wf, chk, runs)
        blocking = [x for x in findings if not x.startswith(("No error", "No notes"))]
        rows.append(
            {
                "id": wf["id"],
                "name": wf.get("name"),
                "active": bool(wf.get("active")),
                "tags": [t.get("name") for t in wf.get("tags") or []],
                "updated": (wf.get("updatedAt") or "")[:10],
                "executions": dict(runs),
                "findings": findings,
                "verdict": "Fix first"
                if blocking
                else ("Ready with gaps" if findings else "Ready to scale"),
                "apps": chk["apps"],
                "has_agent": chk["has_agent"],
            }
        )
    summary = {
        "instance": base,
        "workflows": len(rows),
        "active": sum(r["active"] for r in rows),
        "executions_read": len(execs),
        "verdicts": dict(Counter(r["verdict"] for r in rows)),
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "estate.json").write_text(
        json.dumps({"summary": summary, "workflows": rows}, indent=1, sort_keys=True)
        + "\n"
    )
    print(json.dumps(summary, indent=1))
    return summary
