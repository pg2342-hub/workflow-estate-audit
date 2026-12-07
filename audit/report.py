"""Combine the code checks and Claude's reading into one estate report.

Verdict per workflow, decided by rules a reviewer can trace:
- Fix first: an open public trigger Claude rates risky, a key typed into node parameters,
  or an AI agent that can take an action needing approval with no approval step.
- Ready with gaps: no blocker, but no error path (failures stop silently).
- Ready to scale: no blocker and an error path.
"""

from __future__ import annotations

import csv
import json
import math
from collections import Counter
from pathlib import Path

from audit.pipeline import load

VERDICTS = ["Fix first", "Ready with gaps", "Ready to scale"]


def blockers(chk: dict, jdg: dict) -> list[str]:
    out = []
    if chk["open_triggers"] and jdg.get("open_trigger_risk") == "risky":
        kinds = sorted({t["kind"] for t in chk["open_triggers"]})
        out.append(f"Open {'/'.join(kinds).lower()} trigger anyone can call")
    if chk["secrets_in_params"]:
        out.append("Key typed into a node instead of the credential store")
    ar = jdg.get("ai_review") or {}
    if (
        ar.get("applies")
        and ar.get("acts_without_approval")
        and ar.get("needs_approval")
    ):
        out.append("AI output acts with no human approval step")
    return out


def verdict(chk: dict, jdg: dict) -> str:
    if blockers(chk, jdg):
        return "Fix first"
    return "Ready to scale" if chk["error_path"] else "Ready with gaps"


def pct(a: int, b: int) -> float:
    return round(100 * a / b, 1) if b else 0.0


def build(out: Path, data: Path = Path("data/templates.jsonl.gz")) -> dict:
    recs = {r["id"]: r for r in load(data)}
    chks = {c["id"]: c for c in load(out / "checks.jsonl")}
    jdgs = {j["id"]: j for j in load(out / "judgments.jsonl")}
    ids = sorted(i for i in chks if i in jdgs)
    rows = []
    for i in ids:
        c, j, r = chks[i], jdgs[i], recs[i]
        b = blockers(c, j)
        rows.append(
            {
                "id": i,
                "name": r["name"],
                "url": r["url"],
                "created": (r.get("createdAt") or "")[:10],
                "function": j["business_function"],
                "process": j["process"],
                "owner_role": j["owner_role"],
                "sensitivity": j["data_sensitivity"],
                "verdict": verdict(c, j),
                "blockers": b,
                "error_path": c["error_path"],
                "has_agent": c["has_agent"],
                "has_model_step": c["has_model_step"],
                # Code finds model nodes and calls to known model APIs; Claude also finds model
                # calls hidden in Code nodes or sent to other AI endpoints.
                "ai_step": c["has_model_step"]
                or bool((j.get("ai_review") or {}).get("applies")),
                "ai_unattended": bool(
                    (j.get("ai_review") or {}).get("acts_without_approval")
                ),
                "ai_needs_approval": bool(
                    (j.get("ai_review") or {}).get("needs_approval")
                ),
                "ai_reason": (j.get("ai_review") or {}).get("reason", ""),
                "approval_steps": len(c["approval_steps"]),
                "open_trigger_risk": j["open_trigger_risk"],
                "secrets": [s["kind"] for s in c["secrets_in_params"]],
                "node_count": c["node_count"],
                "apps": c["apps"],
                "actions": j["consequential_actions"],
                "top_fix": j["top_fix"],
            }
        )

    n = len(rows)
    agents = [r for r in rows if r["has_agent"]]
    ai = [r for r in rows if r["ai_step"]]
    ai_act = [r for r in ai if r["ai_unattended"] and r["ai_needs_approval"]]
    agent_act = [r for r in agents if r["ai_unattended"] and r["ai_needs_approval"]]
    v = Counter(r["verdict"] for r in rows)
    by_fn = {}
    for fn in sorted({r["function"] for r in rows}):
        sub = [r for r in rows if r["function"] == fn]
        by_fn[fn] = {
            "n": len(sub),
            **{k: sum(r["verdict"] == k for r in sub) for k in VERDICTS},
        }
    blocker_counts = Counter(b for r in rows for b in r["blockers"])
    summary = {
        "workflows": n,
        "created_from": min(r["created"] for r in rows) if rows else "",
        "created_to": max(r["created"] for r in rows) if rows else "",
        "verdicts": {k: v.get(k, 0) for k in VERDICTS},
        "verdict_pct": {k: pct(v.get(k, 0), n) for k in VERDICTS},
        "no_error_path": sum(not r["error_path"] for r in rows),
        "with_model_step": len(ai),
        "ai_acts_needing_approval": len(ai_act),
        "ai_acts_needing_approval_pct_of_ai": pct(len(ai_act), len(ai)),
        "ai_with_any_approval_step": sum(r["approval_steps"] > 0 for r in ai),
        "with_agent": len(agents),
        "agent_acts_needing_approval": len(agent_act),
        "agent_acts_needing_approval_pct_of_agents": pct(len(agent_act), len(agents)),
        "agents_with_any_approval_step": sum(r["approval_steps"] > 0 for r in agents),
        # Counted only where code also found an open trigger, so it matches the blocker rule.
        "open_trigger_risky": sum(
            any(b.startswith("Open ") for b in r["blockers"]) for r in rows
        ),
        "keys_in_params": sum(bool(r["secrets"]) for r in rows),
        "sensitive": sum(
            r["sensitivity"]
            in ("customer personal data", "financial", "health", "credentials")
            for r in rows
        ),
        "blockers": dict(blocker_counts.most_common()),
        "by_function": by_fn,
        "median_nodes": sorted(r["node_count"] for r in rows)[n // 2] if rows else 0,
        "mean_nodes": round(math.fsum(r["node_count"] for r in rows) / n, 1)
        if n
        else 0,
    }
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n"
    )
    (out / "workflows.json").write_text(
        json.dumps(rows, indent=1, sort_keys=True) + "\n"
    )
    with open(out / "workflows.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        cols = [
            "id",
            "name",
            "function",
            "process",
            "owner_role",
            "sensitivity",
            "verdict",
            "blockers",
            "error_path",
            "has_agent",
            "top_fix",
            "url",
        ]
        w.writerow(cols)
        for r in rows:
            w.writerow(
                [("; ".join(r[c]) if isinstance(r[c], list) else r[c]) for c in cols]
            )
    print(
        json.dumps(
            {
                k: summary[k]
                for k in (
                    "workflows",
                    "verdicts",
                    "with_agent",
                    "agent_acts_needing_approval",
                    "no_error_path",
                    "keys_in_params",
                    "open_trigger_risky",
                )
            },
            indent=1,
        )
    )
    return summary
