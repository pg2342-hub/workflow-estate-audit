"""Load 12 public templates into a fresh local n8n as a sample team estate, plus the weekly digest.

The templates come from data/templates.jsonl.gz (the same 1,000 the library audit reads). Nothing
in the estate is invented: these are real community workflows, imported as they were published.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from audit.pipeline import load

BASE = os.environ.get("N8N_BASE", "http://127.0.0.1:5678")
KEY = os.environ["N8N_API_KEY"]
ESTATE = {  # template id -> the team that would own it
    23526: "IT ops",
    23974: "IT ops",
    23649: "Security",
    22447: "Engineering",
    23434: "Support",
    23397: "Support",
    22681: "IT ops",
    23583: "Platform",
    22416: "People",
    23090: "Engineering",
    22417: "Platform",
    23718: "Finance",
}
# n8n 2.x will not activate a workflow whose credentials are missing, so the estate is imported
# inactive, as a team would find it right after a migration. Executions come from manual runs.


def dedupe(nodes):
    """Some published templates repeat a sticky-note name, which n8n 2.x rejects on import."""
    seen = {}
    for n in nodes:
        k = n["name"]
        if k in seen:
            seen[k] += 1
            n["name"] = f"{k} {seen[k]}"
        else:
            seen[k] = 1
    return nodes


def call(method, path, body=None):
    req = urllib.request.Request(
        BASE + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"X-N8N-API-KEY": KEY, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return {"error": e.code, "body": e.read().decode()[:300]}


recs = {r["id"]: r for r in load("data/templates.jsonl.gz")}
created = {}
for tid in ESTATE:
    r = recs[tid]
    wf = r["workflow"]
    res = call(
        "POST",
        "/api/v1/workflows",
        {
            "name": r["name"],
            "nodes": dedupe(wf["nodes"]),
            "connections": wf["connections"],
            "settings": {"executionOrder": "v1"},
        },
    )
    if "id" not in res:
        print("import failed", tid, res)
        continue
    created[tid] = res["id"]
cred = sys.argv[1]
d = json.loads(Path("n8n/weekly_estate_digest.json").read_text())
for n in d["nodes"]:
    if "credentials" in n:
        n["credentials"]["n8nApi"]["id"] = cred
res = call(
    "POST",
    "/api/v1/workflows",
    {
        "name": d["name"],
        "nodes": d["nodes"],
        "connections": d["connections"],
        "settings": d["settings"],
    },
)
print("digest", res.get("id"), res.get("error"), res.get("body", "")[:200])
Path("results/live/seeded.json").write_text(
    json.dumps({"estate": created, "digest": res.get("id")}, indent=1)
)
print(len(created), "workflows imported")
