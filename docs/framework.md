# Lantern → Amazon Bedrock AgentCore

Lantern is Contoso's SRE triage agent. Today each engineer runs it on their own Windows laptop. This is the plan for running it as one hosted service on Amazon Bedrock AgentCore.

**The short version:** the agent's logic doesn't change. What changes is everything that assumes one person on their own laptop: the logins, the local files and the build.

## Today

```mermaid
flowchart LR
    subgraph laptop["Engineer's Windows laptop, on the corporate network"]
        browser(["Browser"]) --> ui["Flask web app<br/>127.0.0.1:5057"]
        ui --> agent["Triage agent<br/>Bedrock Converse tool loop<br/>about 34 read-only tools"]
        state[("Chat history, settings<br/>SQLite file")] --- ui
        data[("Graph file<br/>DuckDB index")] --- agent
    end

    subgraph outside["Systems it calls"]
        snow["ServiceNow"]
        dt["Dynatrace"]
        bedrock["Amazon Bedrock<br/>model + guardrail"]
    end

    agent -- "engineer's browser session" --> snow
    agent -- "engineer's personal token" --> dt
    agent -- "engineer's AWS keys" --> bedrock

    classDef personal fill:#fde9c8,stroke:#b26a00,color:#1a1a1a
    classDef local fill:#e8eaed,stroke:#5f6368,color:#1a1a1a
    class snow,dt,bedrock personal
    class data,state local
```

Every arrow leaving the laptop uses the engineer's own login. Everything in grey is a file on that laptop.

## Target

```mermaid
flowchart LR
    user(["Engineer's browser"]) -- "corporate SSO" --> ui

    subgraph aws["AWS account"]
        ddb[("DynamoDB<br/>chat history, settings<br/>per user")] --- ui
        ui["UI tier<br/>Flask on Fargate<br/>or App Runner"] -- "InvokeAgentRuntime<br/>streamed events" --> rt
        s3[("S3<br/>graph + DuckDB<br/>snapshot")] --- rt
        secrets["Secrets Manager<br/>Dynatrace token"] --- rt
        rt["AgentCore Runtime<br/>agentcore_entrypoint.py<br/>runs the same agent loop"]
    end

    subgraph outside["Systems it calls"]
        bedrock["Amazon Bedrock<br/>model + guardrail"]
        dt["Dynatrace"]
        snow["ServiceNow"]
    end

    rt -- "service role" --> bedrock
    rt -- "service token" --> dt
    rt -. "as the user<br/>(open decision)" .-> snow

    classDef service fill:#d7f0dd,stroke:#1e7b34,color:#1a1a1a
    classDef open fill:#fbd5d5,stroke:#b3261e,color:#1a1a1a
    classDef store fill:#dbe7fb,stroke:#1a56b0,color:#1a1a1a
    class dt,bedrock,secrets service
    class snow open
    class ddb,s3 store
```

- **Two tiers.** AgentCore Runtime can't serve web pages; it only answers API calls. So the Flask UI stays as a thin front end and owns everything tied to a user: sign-in, chat history, settings and downloads.
- **The runtime keeps nothing between requests.** Each call brings the question and the chat history with it.
- **Red is the one item with no agreed path yet:** how the service calls ServiceNow as the user.

## What has to change

| Area | Today | Hosted |
|---|---|---|
| ServiceNow login | The engineer's browser session | Open decision. The hosted agent runs without ServiceNow until then. |
| Dynatrace login | Personal token in a `.env` file | Read-only service token in Secrets Manager |
| AWS login | Personal keys from browser SSO | The runtime's own IAM role |
| Sign-in to the app | None (it only listens on the laptop) | Corporate SSO in front of the UI |
| Chat history and settings | One SQLite file, one global config | DynamoDB, keyed by user |
| Graph and DuckDB snapshot | Local files | S3, fetched by the runtime |
| Build | Windows, with no Docker available | Zip deployment, or an image built in the cloud |
| Spend | The tool-round budget renews without limit | Hard caps in the adapter |
| Query safety | "Read-only" connections on the user's own disk | DuckDB locked down, no secrets on disk |
| Guardrail | Enforced by the account or org | Same enforcement confirmed in the hosting account |
| Network | VPN and corporate proxy | VPC egress, if the services restrict by source address |

Each row is explained in [challenges.md](challenges.md). The login rows are summarised for a wider audience in [blockers.md](blockers.md).

## What stays the same

- **The agent loop.** `agent_triage.run_stream()` already yields events in the format AgentCore streams.
- **All the tools and the system prompt.**
- **The browser JavaScript.** The hosted UI relays the same events the Ask tab receives today.
- **The chat-history interface.** A DynamoDB backend is already written.
- **Every existing file, in Phase 1.** The move starts with one new file, `graph/agentcore_entrypoint.py`. See [deployment.md](deployment.md).

## Phases

| Phase | What happens | Done when |
|---|---|---|
| **0. Groundwork** | AWS account, model access, guardrail check. Dry run of the adapter on a laptop. Raise the access requests in [blockers.md](blockers.md). | The dry run answers a question, and a test model call from the account succeeds |
| **1. Agent in AgentCore** | Zip deployment, snapshot in S3, Dynatrace token in Secrets Manager. No ServiceNow. | Graph, DuckDB and Dynatrace questions give the same answers as the laptop version |
| **2. Hosted UI** | Flask behind corporate SSO, relaying to the runtime. Chat history in DynamoDB, per user. | Two users see only their own chats |
| **3. ServiceNow** | Whichever login route is approved. This also turns on the Change impact tab. | A user's lookups return what their own permissions allow |
| **4. Run it properly** | Snapshot refresh pipeline, dashboards and alarms, caps tuned, model upgrade. | It runs with nobody's laptop involved |

## Open decisions

1. **ServiceNow login:** which route is acceptable? This has the longest lead time.
2. **Who the runtime trusts:** the user's SSO token, or the UI tier's role. This follows from decision 1.
3. **Network:** does the runtime need VPC mode?
4. **Dynatrace credential:** a service-user token, or an OAuth client?
5. **Deployment:** zip or container. Recommendation: zip first.

The options behind each are in [challenges.md](challenges.md).

## More detail

| Document | What it covers |
|---|---|
| [challenges.md](challenges.md) | Each challenge: what happens today, why it breaks when hosted, and the answer |
| [deployment.md](deployment.md) | The adapter, building without Docker, and the snapshot in S3 |
| [blockers.md](blockers.md) | One page on the access and credential blockers, written to paste into a wiki |
