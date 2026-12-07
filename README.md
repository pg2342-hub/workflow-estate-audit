# workflow-estate-audit

Reads every n8n workflow in an instance or a template library and says which are ready to scale and what to fix first.

Demo page: https://pranavgudise.dev/workflow-estate-audit/

## What it found

**Public library.** The 1,000 newest free templates in n8n's library (published 2026-10-16 to 2026-12-04):

| Verdict | Workflows | Rule |
|---|---|---|
| Fix first | 382 | an open trigger Claude rates risky, a key typed into a node, or AI output that acts with no approval step where one is needed |
| Ready with gaps | 408 | no blocker, but no error branch or error trigger in the workflow |
| Ready to scale | 210 | no blocker and an error path |

- 573 workflows call a model. In 128 of them the model's output goes on to send, update or pay with no person in between, where Claude judged a person should look first. 147 have any approval step.
- 309 have a webhook, form or chat trigger that anyone can call and Claude rates risky. 19 have a key typed into a node.
- Error handling is often set per instance, which a template does not carry, so "no error path" counts only handling built into the workflow.

**Live instance.** 12 of those templates imported into a self-hosted n8n 2.50.8 and read through the n8n public API: 7 fix first, 2 ready with gaps, 3 ready to scale.

## How it works

1. `fetch` pulls templates from api.n8n.io (run in GitHub Actions, `.github/workflows/fetch.yml`).
2. `check` runs code-only checks on each workflow graph: public triggers and their auth, keys in parameters, error paths, model steps, approval steps, and what an AI step can reach downstream.
3. `judge` sends each workflow and its check facts to Claude (claude-opus-5-5, Message Batches, cached system prompt) for what code cannot judge: business function, data sensitivity, open trigger risk, whether an AI step's action should wait for a person, and the first fix. The 1,000-workflow run cost $8.10.
4. `report` turns both into a verdict per workflow with rules a reviewer can trace (`audit/report.py`), plus `results/workflows.csv`.
5. `live` reads a running n8n instance (workflows and executions) with the same checks and no model calls.

## The weekly digest workflow

`n8n/weekly_estate_digest.json` is an n8n workflow that runs the checks inside n8n every Monday at 8 AM: it reads every workflow through the n8n node, checks each one in a Code node (`n8n/digest_code.js`) and posts the digest to Slack. Import it, add an n8n API credential for the instance, connect Slack and enable the last step. `results/live/digest_output.json` is the digest it wrote on the test instance.

![Weekly estate digest in the n8n editor](docs/img/digest_canvas.png)

## Run it

```
pip install -r requirements.txt
python -m audit fetch -n 1000          # needs access to api.n8n.io
python -m audit check
ANTHROPIC_API_KEY=... python -m audit judge
python -m audit report
N8N_API_KEY=... python -m audit live --base http://localhost:5678
python -m pytest -q
```

`scripts/seed_live_instance.py` loads the 12-template test estate into a fresh n8n; `scripts/build_demo.py` rebuilds the demo page.
