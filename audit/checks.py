"""Structural checks on one n8n workflow. Pure code, no model calls.

Each check answers a question a deployment team asks before a workflow is scaled:
who can start it, what happens when it fails, where its keys live, and whether an
AI agent can act on the outside world without a person signing off.
"""

from __future__ import annotations

import re
from collections import defaultdict, deque

STICKY = "n8n-nodes-base.stickyNote"

PUBLIC_TRIGGERS = {
    "n8n-nodes-base.webhook": "Webhook",
    "n8n-nodes-base.formTrigger": "Form",
    "@n8n/n8n-nodes-langchain.chatTrigger": "Chat",
}
AGENT_TYPES = {"@n8n/n8n-nodes-langchain.agent", "@n8n/n8n-nodes-langchain.agentTool"}


def is_agent(node: dict) -> bool:
    """An AI agent node: the LangChain agent, or the OpenAI node run as an assistant (it can call tools)."""
    t = node.get("type", "")
    if t in AGENT_TYPES:
        return True
    return (
        t == "@n8n/n8n-nodes-langchain.openAi"
        and (node.get("parameters") or {}).get("resource") == "assistant"
    )


WRITE_OPS = {
    "send",
    "sendandwait",
    "create",
    "update",
    "delete",
    "upsert",
    "post",
    "append",
    "appendorupdate",
    "reply",
    "publish",
    "insert",
    "executequery",
    "add",
    "remove",
    "move",
    "patch",
    "put",
    "share",
    "invite",
    "copy",
    "submit",
    "charge",
    "refund",
    "transfer",
    "createorupdate",
    "sendmessage",
    "sendemail",
    "write",
    "upload",
    "deletefile",
    "clear",
    "edit",
    "approve",
    "close",
    "merge",
}
CORE_PREFIXES = (
    "n8n-nodes-base.set",
    "n8n-nodes-base.if",
    "n8n-nodes-base.switch",
    "n8n-nodes-base.merge",
    "n8n-nodes-base.code",
    "n8n-nodes-base.function",
    "n8n-nodes-base.noOp",
    "n8n-nodes-base.wait",
    "n8n-nodes-base.splitInBatches",
    "n8n-nodes-base.splitOut",
    "n8n-nodes-base.aggregate",
    "n8n-nodes-base.filter",
    "n8n-nodes-base.sort",
    "n8n-nodes-base.limit",
    "n8n-nodes-base.dateTime",
    "n8n-nodes-base.itemLists",
    "n8n-nodes-base.removeDuplicates",
    "n8n-nodes-base.summarize",
    "n8n-nodes-base.respondToWebhook",
    "n8n-nodes-base.stopAndError",
    "n8n-nodes-base.executeWorkflow",
    "n8n-nodes-base.html",
    "n8n-nodes-base.markdown",
    "n8n-nodes-base.xml",
    "n8n-nodes-base.crypto",
    "n8n-nodes-base.convertToFile",
    "n8n-nodes-base.extractFromFile",
    "n8n-nodes-base.compareDatasets",
    "n8n-nodes-base.renameKeys",
    "n8n-nodes-base.form",
    "n8n-nodes-base.readWriteFile",
    "n8n-nodes-base.moveBinaryData",
    "n8n-nodes-base.editImage",
    "n8n-nodes-base.debugHelper",
    "@n8n/n8n-nodes-langchain.",
)

MODEL_HOSTS = re.compile(
    r"api\.openai\.com|api\.anthropic\.com|generativelanguage\.googleapis\.com|openrouter\.ai|api\.groq\.com|"
    r"api\.mistral\.ai|api\.perplexity\.ai|api\.deepseek\.com|api\.together\.xyz|api\.x\.ai|api\.cohere",
    re.IGNORECASE,
)
SECRET_PATTERNS = [
    ("Anthropic key", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("OpenAI-style key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}")),
    ("Slack token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Bearer token", re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]{24,}")),
]
AUTH_FIELD = re.compile(
    r"^(authorization|token|bearer)$|api[-_ ]?key|apikey|access[-_ ]?token|auth[-_ ]?token|secret|password|private[-_ ]?key",
    re.IGNORECASE,
)
KEY_IN_URL = re.compile(
    r"[?&](api_?key|apikey|key|token|access_token|auth)=([^&{}=\s]{8,})", re.IGNORECASE
)
MODEL_NODE = re.compile(
    r"langchain\.(lmChat|lm[A-Z]|chainLlm|chainSummarization|informationExtractor|textClassifier|sentimentAnalysis|openAi|anthropic|googleGemini|agent)|"
    r"n8n-nodes-base\.(openAi|anthropic|googleGemini|mistralAi|perplexity)",
)
PLACEHOLDER = re.compile(
    r"your|<|>|\{|x{4,}|\*{3,}|here|replace|example|placeholder|insert|paste|dummy|test",
    re.IGNORECASE,
)


def _nodes(wf: dict) -> list[dict]:
    return [
        n
        for n in wf.get("nodes", [])
        if n.get("type") != STICKY and not n.get("disabled")
    ]


def _op(node: dict) -> str:
    p = node.get("parameters") or {}
    op = p.get("operation") or ""
    return str(op).lower() if isinstance(op, str) else ""


def _is_trigger(t: str) -> bool:
    return t.endswith(("Trigger", ".webhook")) or t in PUBLIC_TRIGGERS


def is_write_action(node: dict) -> bool:
    """A node that changes something outside n8n (sends, creates, updates, deletes, posts)."""
    t = node.get("type", "")
    p = node.get("parameters") or {}
    if t in (
        "n8n-nodes-base.httpRequest",
        "@n8n/n8n-nodes-langchain.toolHttpRequest",
        "n8n-nodes-base.httpRequestTool",
    ):
        if MODEL_HOSTS.search(str(p.get("url", ""))):
            return False  # a POST to a model API asks a question; it changes nothing outside
        return str(p.get("method", "GET")).upper() in {"POST", "PUT", "PATCH", "DELETE"}
    if t.startswith(CORE_PREFIXES) and not t.endswith("Tool"):
        return False
    if _is_trigger(t):
        return False
    op = _op(node)
    if op:
        return op.replace("_", "") in WRITE_OPS or any(
            op.startswith(w)
            for w in ("send", "create", "update", "delete", "post", "upsert", "append")
        )
    # Nodes without an operation field default to their first operation; for messaging apps that is "send".
    return any(
        k in t.lower()
        for k in (
            "slack",
            "telegram",
            "discord",
            "twilio",
            "gmail",
            "emailsend",
            "whatsapp",
            "teams",
            "smtp",
        )
    )


def is_approval_step(node: dict) -> bool:
    """A step where a person must respond before the workflow continues."""
    t = node.get("type", "")
    p = node.get("parameters") or {}
    if _op(node) == "sendandwait" or "hitl" in t.lower():
        return True
    if t == "n8n-nodes-base.wait" and str(p.get("resume", "")) in ("webhook", "form"):
        return True
    return t == "n8n-nodes-base.form"


def _graph(wf: dict) -> tuple[dict[str, list[str]], dict[str, list[tuple[str, str]]]]:
    """main edges (src -> dst) and ai edges (target agent -> [(tool node, kind)])."""
    main: dict[str, list[str]] = defaultdict(list)
    ai: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for src, outs in (wf.get("connections") or {}).items():
        for kind, branches in (outs or {}).items():
            for branch in branches or []:
                for e in branch or []:
                    if not isinstance(e, dict) or "node" not in e:
                        continue
                    if kind == "main":
                        main[src].append(e["node"])
                    else:
                        ai[e["node"]].append((src, kind))
    return main, ai


def _walk_strings(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk_strings(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_strings(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        yield path, obj


def _auth_values(obj):
    """Values of name/value pairs (headers, query, body) whose name is an auth field."""
    if isinstance(obj, dict):
        name = obj.get("name")
        if (
            isinstance(name, str)
            and AUTH_FIELD.search(name.strip())
            and isinstance(obj.get("value"), str)
        ):
            yield name, obj["value"]
        for v in obj.values():
            yield from _auth_values(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _auth_values(v)


def secrets_in_parameters(nodes: list[dict]) -> list[dict]:
    """Keys typed into node parameters instead of the credential store."""
    found = []
    for n in nodes:
        params = n.get("parameters") or {}
        for _, s in _walk_strings(params):
            if s.startswith("="):
                continue
            for label, rx in SECRET_PATTERNS:
                m = rx.search(s)
                if m and not PLACEHOLDER.search(m.group(0)):
                    found.append(
                        {"node": n.get("name"), "kind": label, "literal": True}
                    )
        for path, s in _walk_strings(params):
            m = (
                KEY_IN_URL.search(s)
                if "url" in path.lower() and not s.startswith("=")
                else None
            )
            if m:
                found.append(
                    {
                        "node": n.get("name"),
                        "kind": "key in URL",
                        "literal": not PLACEHOLDER.search(m.group(2)),
                    }
                )
        for _, v in _auth_values(params):
            v = v.strip()
            if not v or v.startswith("=") or "{{" in v:
                continue
            found.append(
                {
                    "node": n.get("name"),
                    "kind": "auth header in node",
                    "literal": not PLACEHOLDER.search(v),
                }
            )
    seen, out = set(), []
    for f in found:
        k = (f["node"], f["kind"])
        if k not in seen:
            seen.add(k)
            out.append(f)
    return out


def check(wf: dict) -> dict:
    nodes = _nodes(wf)
    by_name = {n.get("name"): n for n in nodes}
    main, ai = _graph(wf)
    settings = wf.get("settings") or {}
    types = [n.get("type", "") for n in nodes]

    triggers = [n for n in nodes if _is_trigger(n.get("type", ""))]
    public = []
    for n in triggers:
        t = n.get("type")
        if t in PUBLIC_TRIGGERS:
            p = n.get("parameters") or {}
            auth = str(p.get("authentication", "none"))
            if t == "@n8n/n8n-nodes-langchain.chatTrigger" and not p.get("public"):
                continue  # chat inside the n8n editor only
            public.append(
                {
                    "node": n.get("name"),
                    "kind": PUBLIC_TRIGGERS[t],
                    "auth": auth != "none",
                }
            )
    open_triggers = [p for p in public if not p["auth"]]

    # Retries alone are not an error path: after the last retry the run still stops with nobody told.
    error_path = (
        bool(settings.get("errorWorkflow"))
        or "n8n-nodes-base.errorTrigger" in types
        or any(n.get("onError") == "continueErrorOutput" for n in nodes)
    )

    agents = [n for n in nodes if is_agent(n)]
    agent_tools = []
    for a in agents:
        for src, kind in ai.get(a.get("name"), []):
            if kind == "ai_tool" and src in by_name:
                tn = by_name[src]
                agent_tools.append(
                    {
                        "agent": a.get("name"),
                        "tool": src,
                        "type": tn.get("type"),
                        "writes": is_write_action(tn)
                        or tn.get("type", "").endswith(
                            ("toolCode", "toolWorkflow", "mcpClientTool")
                        ),
                        "approval": is_approval_step(tn),
                    }
                )

    # Downstream write actions reachable from an agent without passing an approval step.
    unattended = []
    for a in agents:
        q, seen = deque([(a.get("name"), False)]), set()
        while q:
            cur, gated = q.popleft()
            for nxt in main.get(cur, []):
                if (nxt, gated) in seen or nxt not in by_name:
                    continue
                seen.add((nxt, gated))
                node = by_name[nxt]
                g = gated or is_approval_step(node)
                if is_write_action(node) and not g:
                    unattended.append(
                        {
                            "agent": a.get("name"),
                            "action": nxt,
                            "type": node.get("type"),
                            "via": "downstream",
                        }
                    )
                q.append((nxt, g))
    for t in agent_tools:
        if t["writes"] and not t["approval"]:
            unattended.append(
                {
                    "agent": t["agent"],
                    "action": t["tool"],
                    "type": t["type"],
                    "via": "tool",
                }
            )

    secrets = secrets_in_parameters(nodes)
    apps = sorted(
        {
            t.split(".")[-1].replace("Tool", "").replace("Trigger", "")
            for t in types
            if not t.startswith(CORE_PREFIXES)
            and t not in PUBLIC_TRIGGERS
            and "scheduleTrigger" not in t
            and "manualTrigger" not in t
        }
    )
    writes = [n.get("name") for n in nodes if is_write_action(n)]

    return {
        "node_count": len(nodes),
        "trigger_kinds": sorted({n.get("type", "").split(".")[-1] for n in triggers}),
        "public_triggers": public,
        "open_triggers": open_triggers,
        "error_path": error_path,
        "retries": sum(bool(n.get("retryOnFail")) for n in nodes),
        "documented": any(n.get("type") == STICKY for n in wf.get("nodes", [])),
        "code_nodes": sum(
            t
            in (
                "n8n-nodes-base.code",
                "n8n-nodes-base.function",
                "n8n-nodes-base.functionItem",
            )
            for t in types
        ),
        "has_agent": bool(agents),
        "has_model_step": any(MODEL_NODE.search(t) for t in types)
        or any(
            MODEL_HOSTS.search(str((n.get("parameters") or {}).get("url", "")))
            for n in nodes
        ),
        "agent_tools": agent_tools,
        "approval_steps": [n.get("name") for n in nodes if is_approval_step(n)],
        "agent_unattended_actions": unattended,
        "secrets_in_params": secrets,
        "write_actions": writes,
        "apps": apps,
    }
