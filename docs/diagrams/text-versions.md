# Text versions of the diagrams

Use these where images can't be uploaded. Paste each one into a code block; it needs no attachment.

## Blockers page: today

```
  Engineer's laptop (on the corporate network)
 +--------------------------------------------+
 |  Triage agent                              |
 |     |                                      |
 |     +-- engineer's browser SSO session ----------->  ServiceNow
 |     |                                      |
 |     +-- engineer's personal token (file) --------->  Dynatrace
 |     |                                      |
 |     +-- engineer's personal AWS keys ------------->  AWS Bedrock (the AI model)
 |                                            |
 +--------------------------------------------+
```

## Blockers page: hosted

```
  Engineer's browser
        |
        |  (4) corporate SSO sign-in
        v
 +--------------------------------------------+
 |  Hosted triage agent (in AWS)              |
 |     |                                      |
 |     +-- (1) no approved method yet --------------->  ServiceNow    <-- BLOCKER
 |     |                                      |
 |     +-- (2) service token ------------------------>  Dynatrace
 |     |                                      |
 |     +-- (3) service role ------------------------->  AWS Bedrock (the AI model)
 |                                            |
 +--------------------------------------------+
        (5) ServiceNow and Dynatrace must accept calls from the service's network address
```

## Blockers page: what unlocks what

```
 (2) Dynatrace service token --+
 (3) AWS account and role -----+-->  Hosted agent      -->  Shared by the team  -->  Same features as
 (5) Network check ------------+     without ServiceNow     needs (4) SSO sign-in    the laptop version
                                                                                     needs (1) ServiceNow
```

## Framework: today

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

## Framework: target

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
