# Lantern → Amazon Bedrock AgentCore: the framework

Lantern is Contoso's SRE triage agent. Today each engineer runs it on their own Windows laptop as a Flask app. This document is the plan for running it as one hosted service on Amazon Bedrock AgentCore. Every system the agent talks to is read-only.

## 1. Current shape

```
 SRE's Windows laptop, on the VPN (one copy per user, also shipped as a PyInstaller ZIP)
 ┌──────────────────────────────────────────────────────────────────────────────────────┐
 │ Browser ──▶ Flask web/app.py  127.0.0.1:5057   tabs: Ask · Cypher · Change impact ·    │
 │              │                                        Config · Connections            │
 │              ├─ /api/query ─────────────▶ LadybugDB file (read-only Cypher)           │
 │              ├─ /api/triage/stream, /api/change-impact/stream (SSE, one handler)      │
 │              │     └─ agent_triage.run_stream()  Bedrock Converse tool loop            │
 │              │          ├─ ~34 read-only tools: graph · DuckDB · Dynatrace DQL ·      │
 │              │          │   ServiceNow (snowq) · change impact · charts/docs/notebooks │
 │              │          └─ org-enforced Bedrock guardrail                             │
 │              ├─ web/session_store.py  → .sessions/sessions.db (SQLite: chats, config) │
 │              └─ connections.py  → browser SSO for ServiceNow + AWS                    │
 │                                                                                      │
 │ Credentials: personal Dynatrace platform token in .env · ServiceNow browser session · │
 │              AWS keys from browser SSO · corporate CA bundle                          │
 │ Data: LadybugDB graph file + operational-index.duckdb, built from local CSV snapshots  │
 └──────────────────────────────────────────────────────────────────────────────────────┘
```

## 2. The challenge

The agent loop isn't the hard part. The hard part is that **everything assumes one person, on their own Windows laptop, signed in through their own browser**:

| # | Today | Why it breaks when hosted | Answer |
|---|---|---|---|
| 1 | **ServiceNow runs as the signed-in user.** snowq reuses a browser SSO session (cookies in `~/.config/snowq`), and results depend on that user's ACLs. | A hosted runtime has no browser, and nobody is there to do SSO or MFA. **OAuth is not enabled on the ServiceNow instance today.** | Needs a change on the ServiceNow side; three routes in decision 1. The code change is confined to **one function, `servicenow_tools._snow_client()`**. Until then the hosted agent runs without ServiceNow. |
| 2 | **Dynatrace uses a personal platform token** from `.env` | A personal token on a shared service | A long-lived **read-only token for a service user**, kept in Secrets Manager. The adapter loads it into `DYNATRACE_API_TOKEN` at startup, so **`agent_tools.py` doesn't change**. |
| 3 | **AWS keys come from browser SSO** | No browser, and the keys belong to a person | The runtime's **execution role** (Bedrock, CloudWatch Logs, the secret, the snapshot bucket). There are no AWS-inspection tools, so no cross-account roles are needed. |
| 4 | **All state is local**: SQLite chat history, config, `out/` files, the graph and DuckDB snapshot files | The microVM is temporary and holds no user identity | The **DynamoDB store already exists** (`STORE_BACKEND=dynamodb`) but needs a `user_id` on every call. The snapshot goes to **S3** and the adapter fetches it. Generated files stream inline at first, S3 later. |
| 5 | **Windows only**: backslash paths, corporate CA bundle | AgentCore Runtime is **linux/arm64** | `ca_bundle=None` is already supported. Every dependency has a Linux arm64 wheel (checked, §6). |
| 6 | **No Docker on desktops, and WSL2 isn't usable** | A Linux image can't be built or tried locally | Don't build on desktops. **Zip deployment needs no image**, and AWS CodeBuild can build one when it's needed (§6). The adapter itself runs on Windows for a dry run. |
| 7 | **Single user, so settings are global**: one `_CONFIG` dict in `app.py`, and `agent_tools.DEFAULT_MAX_ROWS` is overwritten on every request | Two users' requests would overwrite each other's settings | Per-user preferences with server-side caps. **One AgentCore session per user and chat** (each session is its own microVM), so module globals never mix users. |
| 8 | **The round budget renews forever** ("no total cap") | One runaway question can spend without limit on a shared bill | The adapter enforces `TRIAGE_MAX_TOTAL_ROUNDS` and a model allow-list |
| 9 | **"Read-only" connections are not a sandbox.** `read_only=True` stops changes to the databases, but SQL and Cypher can still read and write other local files (tested: DuckDB `read_text()` and `COPY … TO`; LadybugDB `LOAD FROM`, `COPY … TO`, `EXPORT DATABASE`). | On a laptop those are the user's own files. Hosted, the model's queries run next to a shared credential, and the model reads untrusted text (tickets, attachments, logs). | DuckDB: the adapter opens the connection with file and network access off. LadybugDB has no such switch, so: no secrets on disk or in runtime environment variables, code directories not writable, one microVM per session. A statement filter in `query_graph()` is a recommended small change. |
| 10 | **The guardrail is enforced by the account or org**, not chosen by the app (`guardrailConfig={"trace":"enabled"}`) | The hosting account must apply the same enforcement, or calls behave differently | Confirm with the cloud team. Create the `/app/guardrails` log group in IaC. |
| 11 | **Network**: laptop on VPN → corporate proxy → Dynatrace SaaS and ServiceNow | The runtime's default egress is the public internet. If either service only accepts corporate source IPs, its calls fail. | To confirm: what the VPN requirement protects. If it's source IPs: **VPC mode** with fixed egress IPs added to the allow-lists, or egress through the corporate proxy (`HTTP(S)_PROXY`, `REQUESTS_CA_BUNDLE` and `AWS_CA_BUNDLE` are already honoured). |

## 3. What doesn't need to change

- **`agent_triage.run_stream()` already has the shape AgentCore needs.** It's a generator of JSON event dicts written for Flask SSE, with cancellation, budget handling, guardrail retry and usage events. AgentCore Runtime streams generator output as `data: <json>` SSE, which is **the same format**.
- **All the tools and the system prompt** (about 34 tools). None of them depend on where they run.
- **The browser JavaScript.** If the hosted UI relays the runtime's SSE unchanged, the Ask tab sees exactly the events it sees today.
- **`session_store.py`'s interface.** The DynamoDB backend is already written.
- **`agent_tools.py`.** The TLS fallback already handles Linux, Dynatrace settings come from environment variables, and the path constants are read at call time.
- **The agent without ServiceNow.** With no session, every ServiceNow tool returns a readable error and the agent carries on, so Phases 1 and 2 don't wait for the ServiceNow decision.

## 4. Target shape

```
 Browser
   │ HTTPS + corporate SSO (ALB OIDC → Microsoft Entra ID)
   ▼
┌───────────────────────────────┐   InvokeAgentRuntime (streaming)    ┌───────────────────────────────────────┐
│ UI tier: web/ Flask (gunicorn) │ ───────────────────────────────────▶│ AgentCore Runtime (linux/arm64)        │
│ ECS Fargate or App Runner      │ ◀─── SSE events, relayed as they are│  agentcore_entrypoint.py               │
│ · serves templates/static      │                                     │   └─ agent_triage.run_stream()          │
│ · user from OIDC claims        │                                     │        ├─ graph / DuckDB (snapshot) ◀───┼── S3
│ · session_store → DynamoDB     │                                     │        ├─ Dynatrace Grail ──────────────┼─▶ DT SaaS
│   (chats, evidence, config)    │                                     │        ├─ ServiceNow (as the user) ─────┼─▶ SNOW
│ · artifacts → S3 (later)       │                                     │        └─ Bedrock Converse + guardrail  │
└───────────────────────────────┘                                     │  execution role · CloudWatch/OTEL       │
                                                                       └──────────────┬────────────────────────┘
                                 AgentCore Identity (per-user ServiceNow token) · Secrets Manager (Dynatrace token)
                                 S3: snapshot, code zip, artifacts · CloudWatch: logs, guardrails · VPC egress if required
```

**Why two tiers:** AgentCore Runtime only answers `/invocations` and `/ping` through an AWS API call. It can't serve web pages to a browser. The Flask UI becomes a thin front end that also owns everything tied to a user: login, chat history, preferences, downloads. The runtime keeps no state between requests. Each call brings the prompt and the history with its evidence.

## 5. The seam: `graph/agentcore_entrypoint.py` (built, 20 tests passing)

This is a new file placed next to `agent_triage.py`. **No existing file changes.**

- `{"action":"triage", "prompt", "history", "model", "max_steps", "max_tokens", "tool_max_rows"}` passes `run_stream()`'s events through unchanged. After `answer`, it adds one `{"event":"evidence"}` event so the UI tier can call `save_tool_evidence`. This one action serves **both the Ask tab and the Change impact tab**, because `app.py` routes both to the same stream handler.
- `{"action":"cypher", "cypher", "params"}` returns `{"event":"result"}`. This serves the Cypher tab.
- At startup it loads the Dynatrace token from Secrets Manager into the environment (`DYNATRACE_API_TOKEN_SECRET_ID`).
- On the first request it:
  - fetches the snapshot from S3 if `TRIAGE_SNAPSHOT_S3_URI` is set, into a directory outside the code, and points `agent_tools` at it
  - opens the DuckDB connection with file and network access off
- Guards:
  - model allow-list (`TRIAGE_ALLOWED_MODELS`)
  - caps on the starting budget, tokens per call and tool row limit
  - a hard total round limit (`TRIAGE_MAX_TOTAL_ROUNDS`), which stops **before** the next tool runs
- If the caller disconnects, the stream is closed. `run_stream`'s `finally` runs and no further Bedrock or tool calls are made.
- The session reports itself busy (`HealthyBusy`) while an investigation runs.

## 6. Building and deploying without Docker

**Dry run on the laptop (no AWS runtime).** `python graph/agentcore_entrypoint.py` listens on `127.0.0.1:8080`, using the existing `.env` and local snapshot. `POST /invocations` with `{"prompt": "..."}` streams the same events the Ask tab receives. The AgentCore SDK is pure Python, so this should work on Windows; it has only been run on Linux so far.

**Route A: zip ("direct code deployment"). No image at all.** AgentCore Runtime runs a zip of code and dependencies from S3. Limits: 250 MB zipped, 750 MB unzipped. Dependencies are installed *for* Linux arm64 from any operating system:

```
uv pip install --python-platform aarch64-manylinux_2_28 --python-version 3.12 \
  --only-binary=:all: --target=build/pkg -r graph/requirements-agentcore.txt
```

- Checked: this resolves and installs every dependency as arm64. The result is 97 MB zipped and 284 MB unzipped, before the application code.
- It differs from the command in the AWS docs in the platform tag. `ladybug==0.17.1` has an arm64 wheel only for `manylinux_2_28`, so the documented `aarch64-manylinux2014` fails.
- `red-black-tree-mod` (needed by `extract-msg`) is published as source only. It is pure Python, and the requirements file marks it as allowed to build.
- The zip then gets `main.py`, `graph/`, `knowledge-base/` (without the DuckDB file) and `tools/snow-query/src/`. The runtime is created with `runtime: PYTHON_3_12` and `entryPoint: ["main.py"]`.
- The starter toolkit (`agentcore configure`, `agentcore launch`) does the install, zip and upload. It tries `manylinux2014` first and falls back to `manylinux_2_28` by itself.
- If the zip is made by hand, use Python's `zipfile` and not Windows Explorer: the runtime requires Unix file permissions (644/755) inside the zip.
- The install needs a package index that carries the arm64 wheels. Confirm the internal mirror does.

**Route B: container built in the cloud.** AWS CodeBuild builds `graph/Dockerfile.agentcore` on an arm64 host and pushes it to ECR. This is what the starter toolkit's `agentcore launch` does by default for containers. Use it if the package outgrows 250 MB or needs system libraries. In this image the code is owned by root and the agent runs as another user, which matters for row 9.

**Snapshot, either route.** Upload the two files under a new prefix for each snapshot, and set `TRIAGE_SNAPSHOT_S3_URI` to that prefix:

```
aws s3 cp graph/contoso_service_graph \
  s3://<bucket>/lantern/<snapshot-id>/graph/contoso_service_graph
aws s3 cp knowledge-base/duckdb/operational-index.duckdb \
  s3://<bucket>/lantern/<snapshot-id>/knowledge-base/duckdb/operational-index.duckdb
```

- The object keys mirror the repo paths. The adapter doesn't need to know the file names.
- Each session is a new microVM, so the snapshot is fetched once per session, on its first request. Its size adds to that first response.
- Keep `ladybug` and `duckdb` at the versions that built the snapshot. DuckDB files are portable between Windows x64 and Linux arm64. LadybugDB files should be, but that hasn't been tested.

**Recommendation:** Route A for Phase 1. Move to Route B if the zip route's code directory (`/var/task`) turns out to be writable by the agent process, or if the package grows.

## 7. Phases

| Phase | Scope | Done when |
|---|---|---|
| **0. Groundwork** | AWS account and region, Bedrock model access, guardrail enforcement. Laptop dry run of the adapter. Check the internal mirror for the arm64 wheels. Find out what the VPN requirement protects. **Open the request with the ServiceNow platform team now** (decision 1); it has the longest lead time. | The dry run answers a question through `/invocations`. A test Converse call from the account succeeds. The cross-install command works against the mirror. |
| **1. Agent in AgentCore, no ServiceNow** | Zip deployment. Snapshot in S3. Dynatrace token in Secrets Manager. Call the runtime from a script. **No existing file changes in this phase.** | The README example questions (graph, DuckDB and live Dynatrace) give the same answers as local Lantern. ServiceNow questions get a clear "not connected" answer. |
| **2. Hosted UI** | Flask on Fargate/App Runner behind ALB OIDC (Entra ID). A relay route that calls InvokeAgentRuntime and streams through. `STORE_BACKEND=dynamodb` with `user_id`. Per-user config. | Two users see only their own Recents. Ask and Cypher tabs work unchanged in the browser. |
| **3. ServiceNow per user** | Whichever route decision 1 lands on, a token branch in `_snow_client()`, a bearer-token constructor in snowq. The Connections tab shows link status. This also turns on the Change impact tab. | A user's lookups return what their ACLs allow. No browser automation anywhere. |
| **4. Run it properly** | Snapshot refresh pipeline that writes a new S3 prefix. Artifacts to S3. Dashboards and alarms (tokens, cost, guardrail hits). Caps tuned. Model upgrade (Sonnet 4.5 is being retired) measured on a set of real questions. | It runs without anyone's laptop involved |

## 8. Decisions needed

1. **ServiceNow identity.** OAuth is not enabled on the instance today, so each route is a request to the ServiceNow platform team:
   - **a. ServiceNow trusts Entra ID tokens** (Application Registry → "Configure an OIDC provider to verify ID tokens"). The user's Entra token, exchanged for one addressed to ServiceNow, is the bearer token. ServiceNow maps it to the user record and ACLs apply as today. No ServiceNow-issued tokens and no second sign-in. *Recommended: ask for this first.*
   - **b. A ServiceNow OAuth application** (authorization code flow). Each user links ServiceNow once, and AgentCore Identity keeps the token.
   - **c. One read-only integration user.** Simplest, but everyone then sees what that account sees, which changes the ACL behaviour. Needs security sign-off, and the system prompt's "runs as the signed-in user" rules change.
   - Routes a and b both sit in ServiceNow's OAuth module, so "not enabled" may cover both.
2. **Who the runtime trusts.** Route 1a needs the user's Entra token to reach the runtime (JWT inbound auth). Routes 1b and 1c also work with the UI tier calling under its own IAM role and passing the user ID. Decide after decision 1.
3. **Snapshot delivery: S3** (settled). Still open: who builds and uploads it once laptops aren't involved (Phase 4).
4. **Network.** Does the runtime need VPC mode? That depends on what the VPN requirement protects (row 11).
5. **Dynatrace credential.** Can a read-only platform token be issued to a service user, or must it be an OAuth client? An OAuth client's tokens are short-lived, so that route needs a small refresh hook in `agent_tools._dynatrace_config()`.
6. **Deployment artifact.** Zip or container (§6). *Recommendation: zip first.*

## 9. Not yet seen (fine to fill in later)

- `web/app.py`: the body of `api_triage_stream()` (how it builds history and saves turns and evidence; the relay has to match), and what the `_EXPORT_DIR` download route serves.
- `tools/snow-query/src/snowq/client.py` and `auth.py`: how `SnowClient` is constructed (needed for Phase 3).
- `blast_radius.py`, `change_impact.py`, `entity_resolver.py`: whether they reach the graph and DuckDB through `agent_tools`, or open their own connections with their own paths. The S3 snapshot path and the DuckDB lock-down only cover `agent_tools`.
- `viz/visualize.py`: `get_connection()` (assumed to open the graph read-only).
- `llm_observability.py`: where it sends data (maps to AgentCore Observability).
- `attachment_parsers.py`: its imports, and whether anything the runtime loads needs it. If not, `extract-msg` leaves the runtime requirements and the `--no-binary` line goes with it.
- `connections.py`: what the Connections tab checks (to be replaced, so low priority).
