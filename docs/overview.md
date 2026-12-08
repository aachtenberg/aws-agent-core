# Lantern: the SRE triage agent

**Ask a question about a service or an incident in plain English. Lantern looks it up across the systems SREs already use, and answers with the evidence.**

It replaces opening four tools and joining the results by hand.

## What you can ask

- "What breaks if host X fails? Draw it."
- "Summarise application Y: tech stack, hosts and critical dependencies."
- "Are there open Dynatrace problems affecting our critical apps right now?"
- "Which changes went in before this incident started?"
- "Which apps share a host with application Z?"

## Where it looks

| Source | What it tells Lantern |
|---|---|
| **Service graph** | How apps, hosts and services depend on each other |
| **Inventory index** | Facts about each app and host, such as tech stack and where it runs |
| **Dynatrace** | What is happening now: health, open problems, logs |
| **ServiceNow** | Incidents and change records, as the signed-in engineer sees them |

## What you get back

- **An answer with its evidence.** Each conclusion is marked as verified, inferred or unknown.
- **Diagrams and charts** drawn from the results.
- **Files to keep:** a Markdown report, or a Dynatrace notebook to import.

## The screens

| Screen | What it is for |
|---|---|
| **Ask** | Ask a question and watch the agent work through it |
| **Change impact** | See which services a set of changes could affect |
| **Cypher** | Query the service graph directly, without the AI |
| **Config** | Choose the model and set limits |
| **Connections** | Check that each system is signed in |

## What it does not do

- **It changes nothing.** Every lookup is read-only.
- **It does not present guesses as facts.** Only what the lookups return counts as evidence.
- **It is not hosted yet.** Today each engineer runs it on their own laptop. The plan to host it is in [framework.md](framework.md).

## How it works, in one line

A Claude model on Amazon Bedrock decides which lookups to run, the lookups run, and the model writes the answer from the results.
