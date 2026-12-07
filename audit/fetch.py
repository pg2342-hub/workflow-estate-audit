"""Pull public workflows from the n8n template library (api.n8n.io).

The library is the largest public set of real n8n workflows. We take the newest N free
templates so the sample reflects what builders publish today, then store each workflow's
nodes, connections and settings in one gzipped JSONL file.
"""

from __future__ import annotations

import gzip
import json
import time
import urllib.request
from pathlib import Path

API = "https://api.n8n.io/api/templates"
UA = {"User-Agent": "workflow-estate-audit/0.1 (public research)"}


def _get(url: str, tries: int = 4) -> dict:
    for i in range(tries):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=UA), timeout=60
            ) as r:
                return json.loads(r.read())
        except (OSError, ValueError):
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))
    raise RuntimeError("unreachable")


def list_newest(n: int, rows: int = 100) -> list[dict]:
    out: list[dict] = []
    page = 1
    while len(out) < n:
        d = _get(f"{API}/search?page={page}&rows={rows}&sort=createdAt:desc")
        batch = d.get("workflows", [])
        if not batch:
            break
        out += [w for w in batch if not w.get("price")]
        page += 1
    return out[:n]


def fetch_workflow(tid: int) -> dict:
    d = _get(f"{API}/workflows/{tid}")["workflow"]
    wf = d.get("workflow") or {}
    return {
        "id": d["id"],
        "name": d.get("name", ""),
        "description": (d.get("description") or "")[:4000],
        "createdAt": d.get("createdAt"),
        "categories": [c.get("name") for c in d.get("categories") or []],
        "source": "n8n-template-library",
        "url": f"https://n8n.io/workflows/{d['id']}",
        "workflow": {
            "nodes": wf.get("nodes", []),
            "connections": wf.get("connections", {}),
            "settings": wf.get("settings") or {},
        },
    }


def main(n: int, out: Path) -> None:
    listing = list_newest(n)
    out.parent.mkdir(parents=True, exist_ok=True)
    kept = 0
    with gzip.open(out, "wt", encoding="utf-8") as f:
        for w in listing:
            try:
                rec = fetch_workflow(w["id"])
            except (
                OSError,
                ValueError,
                KeyError,
            ) as e:  # a removed template should not stop the run
                print(f"skip {w['id']}: {e}")
                continue
            f.write(json.dumps(rec, sort_keys=True) + "\n")
            kept += 1
            time.sleep(0.15)
    print(f"wrote {kept} workflows to {out}")
