"""Build docs/index.html from docs/template.html and the committed results.

    python scripts/build_demo.py

Reads results/summary.json, results/workflows.json, results/live/estate.json,
results/live/digest_output.json and results/live/seeded.json. Every number on the page comes
from those files.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
R = ROOT / "results"
V = ["Fix first", "Ready with gaps", "Ready to scale"]


def jl(p: Path):
    return json.loads(p.read_text())


def short(name: str) -> str:
    """Template titles run long ('X with A, B and C'); keep the part before ' with '."""
    head = name.split(" with ")[0]
    return head if len(head) >= 12 else name


def library() -> dict:
    s = jl(R / "summary.json")
    rows = jl(R / "workflows.json")
    n = s["workflows"]
    groups = []
    for fn, g in sorted(s["by_function"].items(), key=lambda kv: -kv[1]["n"]):
        sub = [r for r in rows if r["function"] == fn and r["verdict"] == "Fix first"]
        sub.sort(key=lambda r: (-r["node_count"], r["id"]))
        ex = [
            {k: r[k] for k in ("name", "url", "verdict", "blockers", "top_fix")}
            for r in sub[:4]
        ]
        groups.append({"name": fn, **g, "examples": ex})
    fix = s["verdicts"]["Fix first"]
    opened = s["open_trigger_risky"]
    ai_act = s["blockers"].get("AI output acts with no human approval step", 0)
    return {
        "summary": s,
        "caption": f"The {n:,} newest free templates in n8n's public library, published {s['created_from']} to {s['created_to']}.",
        "headline": f"{fix} of {n:,} would need a fix before a team leans on them",
        "takeaway": f"The most common blockers: <b>a webhook, form or chat trigger anyone can call</b> ({opened} workflows) "
        f"and <b>AI output that acts with no approval step</b> ({ai_act}). "
        f"{s['no_error_path']} of {n:,} have no error branch or error trigger of their own.",
        "groups": groups,
        "hint": "Each tile is one business function. Its bar shows the split of verdicts.",
    }


def live() -> dict:
    e = jl(R / "live" / "estate.json")
    seeded = jl(R / "live" / "seeded.json")
    url = {
        wid: f"https://n8n.io/workflows/{tid}" for tid, wid in seeded["estate"].items()
    }
    rows = []
    for w in e["workflows"]:
        runs = sum(w["executions"].values())
        rows.append(
            {
                "id": w["id"],
                "name": w["name"],
                "short": short(w["name"]),
                "verdict": w["verdict"],
                "findings": w["findings"],
                "runs": runs,
                "runtext": ", ".join(
                    f"{v} {k}" for k, v in sorted(w["executions"].items())
                ),
                "url": url.get(w["id"], ""),
            }
        )
    order = {k: i for i, k in enumerate(V)}
    rows.sort(key=lambda r: (order[r["verdict"]], r["short"]))
    s = {
        "workflows": len(rows),
        "verdicts": {k: sum(r["verdict"] == k for r in rows) for k in V},
    }
    fix = s["verdicts"]["Fix first"]
    return {
        "summary": s,
        "caption": f"A self-hosted n8n with {len(rows)} public templates imported as a team's estate, read through the n8n API.",
        "headline": f"{fix} of {len(rows)} need a fix first",
        "takeaway": "Code checks only, no model calls, the same checks the weekly digest runs inside n8n. "
        f"Run history comes from the executions API ({sum(r['runs'] for r in rows)} manual runs so far, both stopped at a step with no working credential).",
        "rows": rows,
        "hint": "Each tile is one workflow on the instance.",
    }


def funnel(s: dict) -> tuple[str, str]:
    n = s["workflows"]
    steps = [
        (n, "Workflows read", ""),
        (
            s["with_model_step"],
            "Call a model",
            "including calls Claude found inside Code nodes",
        ),
        (
            s["ai_acts_needing_approval"],
            "Act on model output with no person",
            "and Claude says the action needs one",
        ),
        (
            s["ai_with_any_approval_step"],
            "Call a model and have any approval step",
            "a send-and-wait, form or wait-for-webhook step",
        ),
    ]
    W, x0, bw, rh = 760, 0, 330, 58
    out = [
        f'<svg viewBox="0 0 {W} {rh * len(steps)}" role="img" aria-label="Funnel from workflows read to AI steps that act with no person">'
    ]
    for i, (v, lab, sub) in enumerate(steps):
        y = i * rh
        w = max(2, bw * v / n)
        fill = "var(--ink)" if i == 2 else ("var(--green)" if i == 3 else "#d9d8d3")
        out.append(
            f'<rect x="{x0}" y="{y + 8}" width="{w:.1f}" height="30" rx="4" fill="{fill}"/>'
        )
        out.append(f'<text class="num" x="{bw + 16}" y="{y + 31}">{v:,}</text>')
        out.append(f'<text class="lbl" x="{bw + 86}" y="{y + 22}">{lab}</text>')
        if sub:
            out.append(f'<text class="sub" x="{bw + 86}" y="{y + 40}">{sub}</text>')
    out.append("</svg>")
    point = (
        f"<b>{s['with_model_step']} of {n:,}</b> workflows call a model. In "
        f"<b>{s['ai_acts_needing_approval']}</b> of them ({s['ai_acts_needing_approval_pct_of_ai']}%), the model's output goes on to "
        "send, update or pay with no person in between, where Claude judged a person should look first. "
        f"Only {s['ai_with_any_approval_step']} of the {s['with_model_step']} have any approval step at all."
    )
    return "".join(out), point


def main() -> None:
    lib, lv = library(), live()
    s = lib["summary"]
    svg, point = funnel(s)
    dig = jl(R / "live" / "digest_output.json")["digest"]
    data = {
        "library": lib,
        "live": lv,
        "ai_point": point,
        "funnel_svg": svg,
        "score": [
            {
                "n": s["blockers"].get("AI output acts with no human approval step", 0),
                "label": "AI output acts with no approval step",
            },
            {"n": s["open_trigger_risky"], "label": "open triggers Claude rates risky"},
            {"n": s["keys_in_params"], "label": "keys typed into a node"},
            {"n": s["no_error_path"], "label": "no error branch or error trigger"},
        ],
        "score_note": "A workflow can have more than one. Error handling is often set for a whole instance (an error workflow in settings), "
        "which a published template does not carry, so the last number counts only error handling built into the workflow itself.",
        "digest": dig,
        "data_note": "Workflows are real: the newest free templates in n8n's public library (api.n8n.io), read as published, plus 12 of them "
        "imported into a self-hosted n8n 2.50.8 for the live run. Runs on that instance were started by hand; nothing is invented. "
        "Verdicts are this tool's opinion, not n8n's.",
    }
    html = (ROOT / "docs" / "template.html").read_text()
    blob = json.dumps(data, sort_keys=True, ensure_ascii=False).replace("</", "<\\/")
    (ROOT / "docs" / "index.html").write_text(html.replace("/*DATA*/null", blob))
    chrome = ROOT / "scripts" / "demo_chrome.py"
    subprocess.run(
        [
            sys.executable,
            str(chrome),
            str(ROOT / "docs" / "index.html"),
            "--repo",
            "workflow-estate-audit",
        ],
        check=True,
    )
    print("wrote docs/index.html")


if __name__ == "__main__":
    main()
