from audit.checks import check, is_write_action, secrets_in_parameters
from audit.report import blockers, verdict


def wf(nodes, connections=None, settings=None):
    return {
        "nodes": nodes,
        "connections": connections or {},
        "settings": settings or {},
    }


def node(name, type_, **params):
    extra = params.pop("_node", {})
    return {"name": name, "type": type_, "parameters": params, **extra}


AGENT = "@n8n/n8n-nodes-langchain.agent"


def test_open_webhook_is_flagged_and_auth_is_not():
    a = check(wf([node("Hook", "n8n-nodes-base.webhook", path="x")]))
    b = check(
        wf(
            [
                node(
                    "Hook",
                    "n8n-nodes-base.webhook",
                    path="x",
                    authentication="headerAuth",
                )
            ]
        )
    )
    assert a["open_triggers"] and not b["open_triggers"]


def test_private_chat_trigger_is_not_public():
    c = check(wf([node("Chat", "@n8n/n8n-nodes-langchain.chatTrigger")]))
    assert c["public_triggers"] == []
    c = check(wf([node("Chat", "@n8n/n8n-nodes-langchain.chatTrigger", public=True)]))
    assert c["open_triggers"][0]["kind"] == "Chat"


def test_error_path_from_settings_node_or_branch():
    assert check(
        wf([node("A", "n8n-nodes-base.set")], settings={"errorWorkflow": "12"})
    )["error_path"]
    assert check(wf([node("E", "n8n-nodes-base.errorTrigger")]))["error_path"]
    assert check(
        wf(
            [
                node(
                    "H",
                    "n8n-nodes-base.httpRequest",
                    _node={"onError": "continueErrorOutput"},
                )
            ]
        )
    )["error_path"]
    assert not check(
        wf([node("H", "n8n-nodes-base.httpRequest", _node={"retryOnFail": True})])
    )["error_path"]
    assert not check(wf([node("A", "n8n-nodes-base.set")]))["error_path"]


def test_write_actions():
    assert is_write_action(node("S", "n8n-nodes-base.slack", operation="post"))
    assert is_write_action(node("G", "n8n-nodes-base.gmail"))  # default op is send
    assert not is_write_action(node("G", "n8n-nodes-base.gmail", operation="getAll"))
    assert is_write_action(node("H", "n8n-nodes-base.httpRequest", method="POST"))
    assert not is_write_action(node("H", "n8n-nodes-base.httpRequest"))
    assert not is_write_action(node("C", "n8n-nodes-base.code"))


def test_agent_downstream_send_without_approval():
    nodes = [
        node("Agent", AGENT),
        node("Send", "n8n-nodes-base.gmail", operation="send"),
    ]
    c = check(
        wf(nodes, {"Agent": {"main": [[{"node": "Send", "type": "main", "index": 0}]]}})
    )
    assert [a["action"] for a in c["agent_unattended_actions"]] == ["Send"]


def test_agent_send_after_approval_is_gated():
    nodes = [
        node("Agent", AGENT),
        node("Ask", "n8n-nodes-base.slack", operation="sendAndWait"),
        node("Send", "n8n-nodes-base.gmail", operation="send"),
    ]
    conn = {
        "Agent": {"main": [[{"node": "Ask", "type": "main", "index": 0}]]},
        "Ask": {"main": [[{"node": "Send", "type": "main", "index": 0}]]},
    }
    c = check(wf(nodes, conn))
    assert c["agent_unattended_actions"] == [] and c["approval_steps"] == ["Ask"]


def test_agent_write_tool():
    nodes = [
        node("Agent", AGENT),
        node("Mail", "n8n-nodes-base.gmailTool", operation="send"),
        node("Read", "n8n-nodes-base.gmailTool", operation="getAll"),
    ]
    conn = {
        "Mail": {"ai_tool": [[{"node": "Agent", "type": "ai_tool", "index": 0}]]},
        "Read": {"ai_tool": [[{"node": "Agent", "type": "ai_tool", "index": 0}]]},
    }
    c = check(wf(nodes, conn))
    assert [a["action"] for a in c["agent_unattended_actions"]] == ["Mail"]


def test_secrets():
    fake = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"
    n = node(
        "H",
        "n8n-nodes-base.httpRequest",
        headerParameters={
            "parameters": [{"name": "Authorization", "value": "Bearer " + "x9" * 20}]
        },
        url="https://api.example.com",
        body=fake,
    )
    kinds = {s["kind"] for s in secrets_in_parameters([n])}
    assert {"auth header in node", "OpenAI-style key", "Bearer token"} <= kinds
    ok = node(
        "H",
        "n8n-nodes-base.httpRequest",
        headerParameters={
            "parameters": [{"name": "Authorization", "value": "={{ $json.token }}"}]
        },
    )
    assert secrets_in_parameters([ok]) == []


def test_verdict_rules():
    c = check(wf([node("A", "n8n-nodes-base.set")], settings={"errorWorkflow": "1"}))
    j = {"open_trigger_risk": "none", "ai_review": {"applies": False}}
    assert verdict(c, j) == "Ready to scale"
    c2 = check(wf([node("A", "n8n-nodes-base.set")]))
    assert verdict(c2, j) == "Ready with gaps"
    j3 = {
        "open_trigger_risk": "none",
        "ai_review": {
            "applies": True,
            "acts_without_approval": True,
            "needs_approval": True,
        },
    }
    assert blockers(c, j3) == ["AI output acts with no human approval step"]
    c4 = check(wf([node("Hook", "n8n-nodes-base.webhook")]))
    assert (
        verdict(c4, {"open_trigger_risk": "acceptable", "ai_review": {}})
        == "Ready with gaps"
    )
    assert verdict(c4, {"open_trigger_risk": "risky", "ai_review": {}}) == "Fix first"


def test_post_to_model_api_is_not_a_write():
    assert not is_write_action(
        node(
            "AI",
            "n8n-nodes-base.httpRequest",
            method="POST",
            url="https://api.openai.com/v1/chat/completions",
        )
    )


def test_openai_node_counts_as_agent_only_in_assistant_mode():
    assert not check(
        wf([node("O", "@n8n/n8n-nodes-langchain.openAi", resource="text")])
    )["has_agent"]
    assert check(
        wf([node("O", "@n8n/n8n-nodes-langchain.openAi", resource="assistant")])
    )["has_agent"]


def test_keys_in_set_fields_and_urls():
    s = node(
        "Config",
        "n8n-nodes-base.set",
        assignments={
            "assignments": [
                {"name": "HUNTER_API_KEY", "value": "YOUR_KEY_HERE", "type": "string"}
            ]
        },
    )
    u = node(
        "Get",
        "n8n-nodes-base.httpRequest",
        url="https://api.example.com/v1/search?api_key=a8f3k29dk3l2m4",
    )
    found = secrets_in_parameters([s, u])
    assert {f["kind"] for f in found} == {"auth header in node", "key in URL"}
    assert [f["literal"] for f in found if f["kind"] == "key in URL"] == [True]


def test_model_step():
    assert check(wf([node("L", "@n8n/n8n-nodes-langchain.lmChatOpenAi")]))[
        "has_model_step"
    ]
    assert check(
        wf(
            [
                node(
                    "H",
                    "n8n-nodes-base.httpRequest",
                    method="POST",
                    url="https://api.anthropic.com/v1/messages",
                )
            ]
        )
    )["has_model_step"]
    assert not check(
        wf([node("H", "n8n-nodes-base.httpRequest", url="https://example.com")])
    )["has_model_step"]
