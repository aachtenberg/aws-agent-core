# SRE triage agent: what blocks running it as a hosted service

## Summary

Today the triage agent runs on each engineer's laptop and borrows that engineer's own logins. A hosted service has no logged-in person and no browser, so every one of those logins needs a replacement that belongs to the service or is passed to it properly.

The agent's logic and tools do not need to change. **The blockers are all access and credentials.**

Owners and statuses below are starting points. Edit them to match your organisation.

## Today: everything rides on the engineer's own logins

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

## Hosted: each login needs a replacement

The numbers match the table below.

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

## Where each login comes from today, and what replaces it

| # | System | How it logs in today (laptop) | Why that can't work hosted | What is needed | Owner | Status |
|---|---|---|---|---|---|---|
| 1 | **ServiceNow** | Reuses the engineer's browser SSO session. Results follow that engineer's ServiceNow permissions. | No browser, and nobody present to complete SSO or MFA. | An approved way for a service to call ServiceNow on behalf of a user. See "ServiceNow options" below. | ServiceNow platform team, Security | **Blocker** until one option below is approved |
| 2 | **Dynatrace** | The engineer's personal platform token, in a local `.env` file. | A personal token must not sit in a shared service. | A read-only token owned by a service identity, stored in AWS Secrets Manager. | Dynatrace platform team | Request needed |
| 3 | **AWS (Bedrock)** | The engineer's temporary AWS keys from browser SSO. | No browser, and the keys belong to a person. | An AWS account and an IAM role for the service, with access to the Bedrock model and the same guardrail enforcement as today. | Cloud team | Request needed |
| 4 | **The agent's own web page** | None. It only listens on the laptop, so whoever is at the laptop is the user. | A shared service must know who each user is, to keep chats separate and to act as the right person in ServiceNow. | Sign-in through corporate SSO (an app registration with the identity provider) and a group that controls who may use it. | Identity team | Request needed |
| 5 | **Network path** | The laptop is on the corporate network (VPN, proxy). | A hosted service starts outside the corporate network. If Dynatrace or ServiceNow only accept corporate addresses, its calls are refused. | Confirm whether either system restricts by source address. If so, give the service a fixed, approved outbound address. | Network team, Cloud team | To confirm |

## ServiceNow options (item 1)

This is the only item with no agreed path. Any of these removes the blocker:

| Option | What it means | Trade-off |
|---|---|---|
| **A. ServiceNow accepts corporate SSO tokens** (recommended) | The user signs in to the agent once with corporate SSO. ServiceNow trusts that sign-in and applies the user's own permissions. | No second sign-in and no change to who can see what. Needs a ServiceNow configuration change. |
| **B. ServiceNow OAuth application** | Each user links their ServiceNow account to the agent once. | Keeps per-user permissions. Needs OAuth enabled in ServiceNow, plus a one-time step for every user. |
| **C. One read-only service account** | The agent calls ServiceNow as a single shared account. | Simplest to set up. Every user then sees what that account can see, so permissions no longer follow the person. Needs Security sign-off. |

## What unlocks what

```
 (2) Dynatrace service token --+
 (3) AWS account and role -----+-->  Hosted agent      -->  Shared by the team  -->  Same features as
 (5) Network check ------------+     without ServiceNow     needs (4) SSO sign-in    the laptop version
                                                                                     needs (1) ServiceNow
```

## What is not blocked

- The agent can run hosted **without ServiceNow** as soon as items 2 and 3 are done (and item 5 is confirmed). Graph, inventory and live Dynatrace questions work. ServiceNow questions return "not connected".
- Item 4 is needed before more than one person uses it.
- ServiceNow lookups and the Change impact view stay unavailable in the hosted version until item 1 is resolved. The laptop version keeps working as it does today.

## Requests to raise

1. **ServiceNow platform team and Security:** which of options A, B or C is acceptable? This has the longest lead time.
2. **Dynatrace platform team:** a read-only token for a service identity.
3. **Cloud team:** an AWS account and role for the service, Bedrock model access, and confirmation that the guardrail applies there.
4. **Identity team:** an SSO app registration and a user group for the agent.
5. **Network team:** do Dynatrace or ServiceNow restrict access by source address?
