# The challenges, one at a time

The agent loop isn't the hard part. The hard part is that everything assumes one person, on their own Windows laptop, signed in through their own browser.

Overview: [framework.md](framework.md).

## Logins

### ServiceNow

- **Today:** the bundled `snowq` library reuses the engineer's browser SSO session (cookies in `~/.config/snowq`). Results depend on that engineer's ACLs.
- **Hosted:** there is no browser, and nobody is there to complete SSO or MFA.
- **Answer:** ServiceNow has to accept another credential. Each route below is a request to the ServiceNow platform team.

| Route | How it works | Trade-off |
|---|---|---|
| **a. ServiceNow trusts corporate SSO tokens** (recommended) | Application Registry → "Configure an OIDC provider to verify ID tokens". The user's SSO token, exchanged for one addressed to ServiceNow, is the bearer token. | No second sign-in, and ACLs apply as today |
| **b. ServiceNow OAuth application** | Authorization code flow. Each user links ServiceNow once and AgentCore Identity keeps the token. | Keeps per-user ACLs. One extra step per user. |
| **c. One read-only integration user** | The agent calls ServiceNow as a single account | Simplest. Everyone sees what that account sees, so it needs security sign-off and the system prompt's "runs as the signed-in user" rules change. |

- Routes a and b both sit in ServiceNow's OAuth module.
- The code change is confined to one function, `servicenow_tools._snow_client()`, plus a way for `snowq` to build a client from a bearer token.
- With no session, every ServiceNow tool already returns a readable error and the agent carries on. So the hosted agent can run without ServiceNow until this is decided.

**Who the runtime trusts** follows from this choice. Route a needs the user's SSO token to reach the runtime (JWT inbound auth). Routes b and c also work with the UI tier calling under its own IAM role and passing the user ID.

### Dynatrace

- **Today:** a personal platform token in `.env`. `agent_tools._dynatrace_config()` reads `DYNATRACE_URL` and `DYNATRACE_API_TOKEN` from the environment on first use and caches them for the life of the process.
- **Hosted:** a personal token can't sit in a shared service.
- **Answer:** a long-lived read-only token for a service user, kept in Secrets Manager. The adapter loads it into `DYNATRACE_API_TOKEN` at startup, so `agent_tools.py` doesn't change.
- **Open:** if only an OAuth client is allowed, its tokens are short-lived, and `_dynatrace_config()` needs a small refresh hook.

### AWS

- **Today:** the engineer's keys from browser SSO.
- **Hosted:** no browser, and the keys belong to a person.
- **Answer:** the runtime's execution role, with access to Bedrock, CloudWatch Logs, the secret and the snapshot bucket. Nothing inspects AWS accounts live (AWS inventory comes from the DuckDB snapshot), so no cross-account roles are needed.

### Sign-in to the app itself

- **Today:** none. The app listens on `127.0.0.1`, so whoever is at the laptop is the user.
- **Hosted:** the service must know who each user is.
- **Answer:** corporate SSO in front of the UI tier (for example ALB OIDC), and a group that controls who may use it.

## State and data

### Chat history and settings

- **Today:** `.sessions/sessions.db` (SQLite) holds chats and config. Settings live in one `_CONFIG` dict in `app.py`, and `agent_tools.DEFAULT_MAX_ROWS` is overwritten on every request.
- **Hosted:** the microVM is temporary, and two users' requests would overwrite each other's settings.
- **Answer:**
  - `session_store.py` already has a DynamoDB backend (`STORE_BACKEND=dynamodb`). It needs a `user_id` on every call.
  - Settings become per-user, with server-side caps.
  - One AgentCore session per user and chat. Each session is its own microVM, so module globals never mix users.

### Graph and DuckDB snapshot

- **Today:** a LadybugDB graph file and `operational-index.duckdb`, built on the laptop from CSV snapshots.
- **Hosted:** there are no local files to start from.
- **Answer:** upload both to S3. The adapter fetches them on the first request of a session. See [deployment.md](deployment.md).

### Generated files

- **Today:** charts, Markdown reports and Dynatrace notebooks are offered for download from the laptop.
- **Answer:** `run_stream()` already sends them inline as events, so they pass straight through. Move them to S3 later if they grow.

## Platform and build

### Linux arm64

- **Today:** Windows only, with backslash paths and a corporate CA bundle.
- **Hosted:** AgentCore Runtime is linux/arm64.
- **Answer:** `ca_bundle=None` is already supported, and `agent_tools` already falls back to the Linux trust store. Every dependency has a Linux arm64 wheel (checked).

### No Docker on desktops

- **Today:** Docker isn't available on desktops, and WSL2 isn't usable.
- **Hosted:** a Linux image can't be built or tried locally.
- **Answer:** don't build on desktops. Zip deployment needs no image, and AWS CodeBuild can build one when it's needed. See [deployment.md](deployment.md).

## Safety and cost

### Spend

- **Today:** the tool-round budget renews without limit.
- **Hosted:** one runaway question spends without limit on a shared bill.
- **Answer:** the adapter enforces a hard round limit (`TRIAGE_MAX_TOTAL_ROUNDS`), a model allow-list, and caps on tokens and rows.

### "Read-only" is not a sandbox

- **Today:** the graph and DuckDB connections are opened `read_only=True`. That stops changes to the databases, but SQL and Cypher can still read and write *other* local files.

| On a `read_only=True` connection | DuckDB 2.0.1 | LadybugDB 0.17.1 |
|---|---|---|
| Write to the database | blocked | blocked |
| Read another local file | allowed (`read_text()`) | allowed (`LOAD FROM`) |
| Write a local file | allowed (`COPY … TO`) | allowed (`COPY … TO`, `EXPORT DATABASE`) |
| With external access switched off in the connection config | all blocked | no such option |

- **Hosted:** on a laptop those are the user's own files. Hosted, the model's queries run next to a shared credential, and the model reads untrusted text (tickets, attachments, logs).
- **Answer:**
  - DuckDB: the adapter opens the connection first, with file and network access off.
  - LadybugDB has no such switch. So: no secrets on disk or in runtime environment variables, code directories not writable by the agent, and one microVM per session.
  - Recommended small change in the application: reject `COPY`, `LOAD`, `EXPORT`, `IMPORT`, `INSTALL` and `ATTACH` in `query_graph()`.

### Guardrail

- **Today:** the Bedrock guardrail is enforced by the account or org. The code only asks for the trace (`guardrailConfig={"trace":"enabled"}`).
- **Hosted:** if the hosting account doesn't apply the same enforcement, calls behave differently.
- **Answer:** confirm with the cloud team. Create the `/app/guardrails` log group in IaC.

## Network

- **Today:** the laptop is on the VPN and goes through the corporate proxy to Dynatrace and ServiceNow.
- **Hosted:** the runtime's default egress is the public internet. If either service only accepts corporate source addresses, its calls fail.
- **Answer:** find out what the VPN requirement protects. If it's source addresses, use VPC mode with fixed egress addresses added to the allow-lists, or send egress through the corporate proxy. `HTTP(S)_PROXY`, `REQUESTS_CA_BUNDLE` and `AWS_CA_BUNDLE` are already honoured.

## Still to look at in the application code

- `web/app.py`: the body of `api_triage_stream()`, which the UI relay has to match, and what the `_EXPORT_DIR` download route serves.
- `snowq`'s `client.py` and `auth.py`: how `SnowClient` is constructed.
- `blast_radius.py`, `change_impact.py`, `entity_resolver.py`: whether they reach the graph and DuckDB through `agent_tools` or open their own connections. The S3 snapshot path and the DuckDB lock-down only cover `agent_tools`.
- `viz/visualize.py`: `get_connection()` is assumed to open the graph read-only.
- `llm_observability.py`: where it sends data.
- `attachment_parsers.py`: whether anything the runtime loads needs it. If not, `extract-msg` leaves the runtime requirements.
- `connections.py`: what the Connections tab checks.
