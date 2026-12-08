# The adapter, and deploying without Docker

Overview: [framework.md](framework.md).

## The adapter: `graph/agentcore_entrypoint.py`

A new file placed next to `agent_triage.py`. No existing file changes. It has 20 passing tests.

```mermaid
flowchart LR
    call["POST /invocations"] --> adapter["agentcore_entrypoint.py<br/>checks limits, prepares data"]
    adapter --> loop["agent_triage.run_stream()<br/>unchanged"]
    loop -- "events, passed through" --> out["SSE stream to the caller"]
```

**Requests**

| Request | What it does | Serves |
|---|---|---|
| `{"action":"triage", "prompt", "history", …}` | Streams `run_stream()`'s events unchanged, then one `evidence` event for the UI to store | Ask tab and Change impact tab |
| `{"action":"cypher", "cypher", "params"}` | Returns one `result` event | Cypher tab |

**What it adds**

- **At startup:** loads the Dynatrace token from Secrets Manager into the environment.
- **On the first request:** fetches the snapshot from S3 if configured, and opens DuckDB with file and network access off.
- **On every request:**
  - a model allow-list
  - caps on the starting budget, tokens per call and rows per tool
  - a hard total round limit, which stops before the next tool runs
- **If the caller disconnects:** the stream closes, and no further model or tool calls are made.

The environment variables are listed in the docstring at the top of the file.

## Dry run on a laptop

`python graph/agentcore_entrypoint.py` listens on `127.0.0.1:8080`, using the existing `.env` and local snapshot. `POST /invocations` with `{"prompt": "..."}` streams the same events the Ask tab receives.

The AgentCore SDK is pure Python, so this should work on Windows. It has only been run on Linux so far.

## Route A: zip deployment (no image)

AgentCore Runtime can run a zip of code and dependencies from S3. Limits: 250 MB zipped, 750 MB unzipped.

Dependencies are installed *for* Linux arm64 from any operating system:

```
uv pip install --python-platform aarch64-manylinux_2_28 --python-version 3.12 \
  --only-binary=:all: --target=build/pkg -r graph/requirements-agentcore.txt
```

- **Checked:** this installs every dependency as arm64. The result is 97 MB zipped and 284 MB unzipped, before the application code.
- **Platform tag:** `ladybug==0.17.1` has an arm64 wheel only for `manylinux_2_28`. The `aarch64-manylinux2014` tag in the AWS docs fails.
- **One source-only package:** `red-black-tree-mod` (needed by `extract-msg`) is pure Python, and the requirements file marks it as allowed to build.
- **Package index:** the install needs an index that carries the arm64 wheels. Confirm the internal mirror does.

The zip then gets `main.py`, `graph/`, `knowledge-base/` (without the DuckDB file) and `tools/snow-query/src/`. The runtime is created with `runtime: PYTHON_3_12` and `entryPoint: ["main.py"]`.

- The starter toolkit (`agentcore configure`, `agentcore launch`) does the install, zip and upload. It tries `manylinux2014` first and falls back to `manylinux_2_28` by itself.
- If the zip is made by hand, use Python's `zipfile` and not Windows Explorer. The runtime requires Unix file permissions (644/755) inside the zip.

## Route B: container built in the cloud

AWS CodeBuild builds `graph/Dockerfile.agentcore` on an arm64 host and pushes it to ECR. The starter toolkit's `agentcore launch` does this by default for containers.

- Use it if the package outgrows 250 MB or needs system libraries.
- In this image the code is owned by root and the agent runs as another user. That matters for the ["read-only is not a sandbox"](challenges.md#read-only-is-not-a-sandbox) finding.

## The snapshot in S3 (either route)

Upload the two files under a new prefix for each snapshot:

```
aws s3 cp graph/contoso_service_graph \
  s3://<bucket>/lantern/<snapshot-id>/graph/contoso_service_graph
aws s3 cp knowledge-base/duckdb/operational-index.duckdb \
  s3://<bucket>/lantern/<snapshot-id>/knowledge-base/duckdb/operational-index.duckdb
```

Then set `TRIAGE_SNAPSHOT_S3_URI=s3://<bucket>/lantern/<snapshot-id>/` on the runtime.

- The object keys mirror the repo paths. The adapter doesn't need to know the file names.
- Each session is a new microVM, so the snapshot is fetched once per session, on its first request. Its size adds to that first response.
- Keep `ladybug` and `duckdb` at the versions that built the snapshot.
- DuckDB files are portable between Windows x64 and Linux arm64. LadybugDB files should be, but that hasn't been tested.

## Which route

Route A for Phase 1. Move to Route B if the zip route's code directory (`/var/task`) turns out to be writable by the agent process, or if the package grows.
