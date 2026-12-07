"""Claude reads each workflow and answers the questions code cannot.

Code already knows the structure (triggers, error paths, keys in parameters, agent tools).
Claude adds the business view: which process the workflow runs, who should own it, how
sensitive its data is, which actions would matter if they went wrong, and whether an AI
agent in it should need a person's sign-off. Runs through the Message Batches API.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

MODEL = "claude-opus-5-5"

FUNCTIONS = [
    "IT and security ops",
    "Sales and CRM",
    "Marketing and content",
    "Customer support",
    "Finance and accounting",
    "HR and recruiting",
    "Engineering and DevOps",
    "Data and reporting",
    "Operations and logistics",
    "Legal and compliance",
    "Personal productivity",
    "Other",
]
SENSITIVITY = [
    "none",
    "internal",
    "customer personal data",
    "financial",
    "health",
    "credentials",
]

SYSTEM = f"""You review n8n workflows the way a deployment strategist would before an enterprise scales them.
You get one workflow: its name, the author's description, its nodes, its connections, and facts that code
already checked. Do not repeat the code checks; add the judgment code cannot make.

Answer with JSON only, in the schema given. Field rules:
- business_function: the team whose work this automates, one of: {", ".join(FUNCTIONS)}.
- process: the business process in plain words, at most 12 words (for example "Triage inbound IT tickets and open Jira issues").
- owner_role: the team or role that should own and maintain it inside a large company (for example "IT service desk lead").
- data_sensitivity: the most sensitive data that flows through it, one of: {", ".join(SENSITIVITY)}.
- consequential_actions: the actions that change something outside n8n and would matter if they went wrong
  (messages to customers or staff, CRM or database writes, posts, payments, deletes, account changes).
  Leave out writes to the workflow's own log sheet or a test channel. Empty list if none.
- ai_review: about every model step (an AI agent node, an LLM chain, or an HTTP call to a model API; has_model_step true).
  applies: true when there is any model step; otherwise false, the two booleans false, and reason "".
  acts_without_approval: true when the model's output, or a tool the agent calls, drives a consequential action
  (sent, posted, published, written to a system of record, money moved, records changed or deleted) with no human approval step in between.
  needs_approval: true when a careful enterprise would want a person to approve that action before it happens
  (anything customer-facing or public, money, deletes, record changes). Internal drafts, internal summaries and alerts to the team,
  and writes to the workflow's own log do not need approval.
  reason: one sentence naming the action and the model step behind it.
- open_trigger_risk: when the facts list a public trigger with no authentication. "none" if there is no such trigger;
  "acceptable" if being reachable by anyone is the point and causes no harm (a public lead form that only stores a row);
  "risky" if anyone on the internet could make it spend money, send messages, change records or run an agent.
- top_fix: the one change you would make before scaling this inside an enterprise, one sentence. If nothing is needed, say so.
Judge what the workflow does as built, not what its description promises."""

SCHEMA = {
    "type": "object",
    "properties": {
        "business_function": {"type": "string", "enum": FUNCTIONS},
        "process": {"type": "string"},
        "owner_role": {"type": "string"},
        "data_sensitivity": {"type": "string", "enum": SENSITIVITY},
        "consequential_actions": {"type": "array", "items": {"type": "string"}},
        "ai_review": {
            "type": "object",
            "properties": {
                "applies": {"type": "boolean"},
                "acts_without_approval": {"type": "boolean"},
                "needs_approval": {"type": "boolean"},
                "reason": {"type": "string"},
            },
            "required": [
                "applies",
                "acts_without_approval",
                "needs_approval",
                "reason",
            ],
            "additionalProperties": False,
        },
        "open_trigger_risk": {
            "type": "string",
            "enum": ["none", "acceptable", "risky"],
        },
        "top_fix": {"type": "string"},
    },
    "required": [
        "business_function",
        "process",
        "owner_role",
        "data_sensitivity",
        "consequential_actions",
        "ai_review",
        "open_trigger_risk",
        "top_fix",
    ],
    "additionalProperties": False,
}


def _short(t: str) -> str:
    return t.replace("n8n-nodes-base.", "").replace("@n8n/n8n-nodes-langchain.", "lc.")


def describe(rec: dict, chk: dict, max_nodes: int = 70) -> str:
    wf = rec["workflow"]
    nodes = [
        n for n in wf.get("nodes", []) if n.get("type") != "n8n-nodes-base.stickyNote"
    ]
    lines = [
        f"Name: {rec.get('name', '')}",
        "",
        "Author's description:",
        (rec.get("description") or "")[:1500].strip(),
        "",
        "Nodes:",
    ]
    for n in nodes[:max_nodes]:
        p = n.get("parameters") or {}
        bits = [f"{n.get('name')} [{_short(n.get('type', ''))}]"]
        for k in (
            "resource",
            "operation",
            "method",
            "resume",
            "authentication",
            "public",
        ):
            if k in p and isinstance(p[k], (str, bool)):
                bits.append(f"{k}={p[k]}")
        for k in (
            "text",
            "promptType",
            "jsCode",
            "url",
            "sendTo",
            "subject",
            "message",
            "channelId",
        ):
            v = p.get(k)
            if isinstance(v, str) and v:
                bits.append(f"{k}={v[:160]!r}")
        if n.get("disabled"):
            bits.append("DISABLED")
        lines.append("- " + " | ".join(bits))
    if len(nodes) > max_nodes:
        lines.append(f"- ... {len(nodes) - max_nodes} more nodes")
    lines += ["", "Connections:"]
    edges = []
    for src, outs in (wf.get("connections") or {}).items():
        for kind, branches in (outs or {}).items():
            for branch in branches or []:
                for e in branch or []:
                    if isinstance(e, dict) and "node" in e:
                        edges.append(
                            f"{src} -> {e['node']}"
                            + ("" if kind == "main" else f" ({kind})")
                        )
    lines += edges[:120] + (
        [f"... {len(edges) - 120} more"] if len(edges) > 120 else []
    )
    facts = {
        k: chk[k]
        for k in (
            "public_triggers",
            "error_path",
            "has_agent",
            "has_model_step",
            "agent_tools",
            "approval_steps",
            "agent_unattended_actions",
            "secrets_in_params",
            "write_actions",
        )
    }
    lines += ["", "Facts code already checked:", json.dumps(facts, sort_keys=True)]
    return "\n".join(lines)


def params(rec: dict, chk: dict) -> dict:
    return {
        "model": MODEL,
        "max_tokens": 4000,
        "output_config": {
            "effort": "low",
            "format": {"type": "json_schema", "schema": SCHEMA},
        },
        "system": [
            {"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}
        ],
        "messages": [{"role": "user", "content": describe(rec, chk)}],
    }


def run_batch(
    data: Path, checks: Path, out: Path, only: Path | None = None, limit: int = 0
) -> None:
    import anthropic
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request

    from audit.pipeline import load

    recs = {r["id"]: r for r in load(data)}
    chks = {c["id"]: c for c in load(checks)}
    done = {}
    if out.exists():
        done = {j["id"]: j for j in load(out)}
    ids = sorted(recs)
    if only:
        ids = [int(x) for x in only.read_text().split()]
    todo = [i for i in ids if i not in done or only]
    if limit:
        todo = todo[:limit]
    print(f"{len(todo)} workflows to judge ({len(done)} already judged)")
    if not todo:
        return
    client = anthropic.Anthropic()
    batch = client.messages.batches.create(
        requests=[
            Request(
                custom_id=str(i),
                params=MessageCreateParamsNonStreaming(**params(recs[i], chks[i])),
            )
            for i in todo
        ]
    )
    print("batch", batch.id)
    while True:
        b = client.messages.batches.retrieve(batch.id)
        if b.processing_status == "ended":
            break
        print("processing", b.request_counts.processing)
        time.sleep(30)
    usage = {"input": 0, "cache_read": 0, "cache_write": 0, "output": 0}
    for res in client.messages.batches.results(batch.id):
        i = int(res.custom_id)
        if res.result.type != "succeeded":
            print("failed", i, res.result.type)
            continue
        msg = res.result.message
        u = msg.usage
        usage["input"] += u.input_tokens
        usage["cache_read"] += u.cache_read_input_tokens or 0
        usage["cache_write"] += u.cache_creation_input_tokens or 0
        usage["output"] += u.output_tokens
        if msg.stop_reason != "end_turn":
            print("stop", i, msg.stop_reason)
            continue
        text = next((blk.text for blk in msg.content if blk.type == "text"), "")
        try:
            done[i] = {"id": i, **json.loads(text)}
        except json.JSONDecodeError:
            print("bad json", i)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for i in sorted(done):
            f.write(json.dumps(done[i], sort_keys=True) + "\n")
    # Batch prices are half of list: Opus 5.5 $2 in / $10 out per million, cache reads $0.10, writes $2.50.
    cost = (
        usage["input"] * 2
        + usage["cache_read"] * 0.10
        + usage["cache_write"] * 2.5
        + usage["output"] * 10
    ) / 1e6
    runs = Path(out.parent, "judge_runs.jsonl")
    with open(runs, "a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "batch": batch.id,
                    "n": len(todo),
                    "model": MODEL,
                    "usage": usage,
                    "cost_usd": round(cost, 2),
                }
            )
            + "\n"
        )
    print(f"judged {len(todo)}; usage {usage}; est cost ${cost:.2f}")
