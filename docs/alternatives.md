# Why not Copilot or the ServiceNow agent?

The organisation already has approved AI platforms: Microsoft Copilot Studio agents and the ServiceNow vendor agent. Why host this agent on AgentCore?

**Short answer:** they would not save the work.

- The agent would have to be rebuilt on them.
- Its data and analysis code would still need hosting somewhere.
- They reach outside tools through MCP, which isn't approved yet.

## What each one can do

| | AgentCore (this plan) | Copilot Studio agent | ServiceNow agent |
|---|---|---|---|
| Run the agent as it is today | **Yes** | No. It is rebuilt in the platform's builder | No. It is rebuilt in the platform's builder |
| Hold the service graph and the analysis code | **Yes** | No. They are hosted elsewhere | No. They are hosted elsewhere |
| Reach its tools without MCP | **Yes.** The tools run inside the agent | Only with a custom connector for each tool | Only with a custom integration for each tool |

## What each one still needs

The numbers match the table in [blockers.md](blockers.md).

| | AgentCore (this plan) | Copilot Studio agent | ServiceNow agent |
|---|---|---|---|
| 1. A way to call ServiceNow as the user | Needed | Needed, unless an approved connector exists | **Not needed** |
| 2. Dynatrace service token | Needed | Needed | Needed |
| 3. Cloud account and role | Needed | Needed, to host the graph | Needed, to host the graph |
| 4. Sign-in set up for the agent | Needed | **Not needed** | **Not needed** |
| 5. Network path confirmed | Needed | Needed | Needed |

Each alternative removes one item. Neither removes the rest.

## What each one is good at

- **ServiceNow agent:** questions that only need ServiceNow data.
- **Copilot:** a place to ask, in Teams, where people are already signed in.
- **This agent:** one answer drawn from the service graph, the index, live Dynatrace data and ServiceNow together.

## Later: use them together

Once MCP is approved, Copilot or ServiceNow can be the front door, with the hosted agent doing the work behind it. The plan doesn't wait for that, and the agent doesn't change when it happens.

Still to confirm: how Copilot Studio would sign in to an AgentCore endpoint.

## To check

1. **Is AgentCore approved?** Bedrock is in use today. AgentCore is a separate service and may need its own approval.
2. **Is there already an approved ServiceNow connector for Copilot?** The way it signs in may also solve item 1 here.
3. **When will MCP be approved?**

## Sources

- [Copilot Studio: MCP tools](https://www.microsoft.com/en-us/microsoft-copilot/blog/copilot-studio/model-context-protocol-mcp-is-now-generally-available-in-microsoft-copilot-studio)
- [Copilot Studio: connecting an outside agent (A2A)](https://learn.microsoft.com/en-us/microsoft-copilot-studio/add-agent-agent-to-agent)
- [ServiceNow: MCP client](https://www.servicenow.com/docs/r/intelligent-experiences/enable-ai-experiences/mcp-client.html)
- [AgentCore Runtime: A2A support](https://aws.amazon.com/blogs/machine-learning/introducing-agent-to-agent-protocol-support-in-amazon-bedrock-agentcore-runtime/)
