"""Write n8n/weekly_estate_digest.json: an n8n workflow that audits its own instance every Monday."""

import json
from pathlib import Path

code = Path("n8n/digest_code.js").read_text()
wf = {
    "name": "Weekly estate digest",
    "nodes": [
        {
            "id": "a1",
            "name": "Every Monday 8 AM",
            "type": "n8n-nodes-base.scheduleTrigger",
            "typeVersion": 1.2,
            "position": [0, 0],
            "parameters": {
                "rule": {
                    "interval": [
                        {"field": "weeks", "triggerAtDay": [1], "triggerAtHour": 8}
                    ]
                }
            },
        },
        {
            "id": "a2",
            "name": "Run now",
            "type": "n8n-nodes-base.manualTrigger",
            "typeVersion": 1,
            "position": [0, 200],
            "parameters": {},
        },
        {
            "id": "a3",
            "name": "Read every workflow",
            "type": "n8n-nodes-base.n8n",
            "typeVersion": 1,
            "position": [260, 100],
            "parameters": {
                "resource": "workflow",
                "operation": "getAll",
                "returnAll": True,
                "filters": {},
                "requestOptions": {},
            },
            "credentials": {"n8nApi": {"id": "CRED_ID", "name": "This instance"}},
        },
        {
            "id": "a4",
            "name": "Check each workflow",
            "type": "n8n-nodes-base.code",
            "typeVersion": 2,
            "position": [520, 100],
            "parameters": {"jsCode": code},
        },
        {
            "id": "a5",
            "name": "Post the digest",
            "type": "n8n-nodes-base.slack",
            "typeVersion": 2.3,
            "position": [780, 100],
            "disabled": True,
            "parameters": {
                "select": "channel",
                "channelId": {
                    "__rl": True,
                    "value": "#automation-council",
                    "mode": "name",
                },
                "text": "={{ $json.digest }}",
                "otherOptions": {},
            },
        },
        {
            "id": "a6",
            "name": "Notes",
            "type": "n8n-nodes-base.stickyNote",
            "typeVersion": 1,
            "position": [-40, -260],
            "parameters": {
                "width": 860,
                "height": 220,
                "content": "## Weekly estate digest\nReads every workflow on this instance through the n8n API and flags what to fix before it scales: public triggers with no auth, keys typed into nodes, no error path, and AI agents that can act with no approval step.\n\nSetup: add an n8n API credential for this instance, then connect Slack (or swap in email) and enable **Post the digest**.",
            },
        },
        {
            "id": "a7",
            "name": "On failure",
            "type": "n8n-nodes-base.errorTrigger",
            "typeVersion": 1,
            "position": [0, 420],
            "parameters": {},
        },
    ],
    "connections": {
        "Every Monday 8 AM": {
            "main": [[{"node": "Read every workflow", "type": "main", "index": 0}]]
        },
        "Run now": {
            "main": [[{"node": "Read every workflow", "type": "main", "index": 0}]]
        },
        "Read every workflow": {
            "main": [[{"node": "Check each workflow", "type": "main", "index": 0}]]
        },
        "Check each workflow": {
            "main": [[{"node": "Post the digest", "type": "main", "index": 0}]]
        },
    },
    "settings": {"executionOrder": "v1"},
}
Path("n8n/weekly_estate_digest.json").write_text(json.dumps(wf, indent=2) + "\n")
print("wrote n8n/weekly_estate_digest.json")
