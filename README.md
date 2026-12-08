# Lantern on Amazon Bedrock AgentCore

Lantern is Contoso's SRE triage agent: a Flask app that each engineer runs on a Windows laptop, with a Bedrock Converse tool loop over a service graph, a DuckDB index, Dynatrace and ServiceNow. This repo is the framework for moving it to Amazon Bedrock AgentCore. The application itself lives in a separate private repo.

| Path | What |
|---|---|
| **`docs/framework.md`** | **Start here.** Today and target diagrams, what has to change, phases and open decisions. |
| `docs/overview.md` | What the agent does, on one page. |
| `docs/challenges.md` | Each challenge in detail: what happens today, why it breaks when hosted, and the answer. |
| `docs/deployment.md` | The adapter, building without Docker, and the snapshot in S3. |
| `docs/blockers.md` | One-page summary of the access and credential blockers, written to paste into a wiki and edit. |
| `docs/diagrams/` | Every diagram as SVG and PNG. `build_diagrams.py` draws them; edit it and re-run to change one. |
| `graph/agentcore_entrypoint.py` | **New file** that goes in the application repo's `graph/` folder next to `agent_triage.py`. It runs `agent_triage.run_stream()` unchanged inside AgentCore Runtime and passes its SSE events through. |
| `main.py` | Entry point for zip deployment. It runs the file above. |
| `graph/requirements-agentcore.txt` | Runtime dependencies (Linux arm64) |
| `graph/Dockerfile.agentcore` | Image for the container route. Not needed for zip deployment. |
| `tests/` | Tests for the entrypoint. `tests/fakes/` stands in for the application's `agent_triage` and `agent_tools`. |

## Running the tests

```bash
uv venv -p 3.12 .venv && uv pip install -p .venv/bin/python bedrock-agentcore duckdb httpx pytest
.venv/bin/python -m pytest -q tests
```

## Invocation contract

See the docstring at the top of `graph/agentcore_entrypoint.py`. `action: "triage"` streams the same events `run_stream()` yields for the Flask UI today, then one `evidence` event. `action: "cypher"` returns one `result` event and serves the Cypher tab.
