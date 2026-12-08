# Why not an existing approved platform?

The question will come up: the organisation already has approved AI platforms, such as Microsoft Copilot Studio agents and the ServiceNow vendor agent (Now Assist AI Agents). Why host this one on AgentCore?

Overview: [framework.md](framework.md). The blockers this page refers to are in [blockers.md](blockers.md).

## The short answer

- **This is hosting for an agent that already exists, not a new agent product.** The agent is working Python code that already calls Amazon Bedrock. AgentCore runs that code as it is. The other platforms would mean rebuilding it in their own builders.
- **Its core is data and code those platforms can't hold.** The service graph, the DuckDB index and the Python analysis on top of them (blast radius, change impact) need somewhere to run. Neither platform runs them, so they would still have to be hosted somewhere and exposed as a tool.
- **The credential blockers mostly stay.** A Copilot agent or a ServiceNow agent calling Dynatrace needs the same service token. Each platform removes one or two blockers and keeps the rest (table below).
- **It needs no MCP.** The agent's tools are Python functions that run inside it. The alternatives reach outside tools mainly through MCP, which is not approved for use yet.
- **It doesn't have to be either/or, later.** Once MCP is approved, the hosted agent can sit behind Copilot, Teams or ServiceNow as the approved front door.

## What each platform does to the blockers

| # | Blocker | AgentCore (this plan) | Copilot Studio agent | ServiceNow AI agent |
|---|---|---|---|---|
| 1 | Calling ServiceNow as the user | Open decision | Still needed, unless an approved ServiceNow connector already exists | **Gone.** It runs inside ServiceNow |
| 2 | Dynatrace service token | Needed | Needed | Needed |
| 3 | Cloud account and role | Needed | Still needed for wherever the graph and index are hosted | Still needed, same reason |
| 4 | Sign-in to the agent | Needed | **Gone.** Users are already signed in | **Gone.** Users are already signed in |
| 5 | Network path | To confirm | To confirm | To confirm for Dynatrace |
| – | Service graph, DuckDB index, Python analysis | Runs as it is | Hosted elsewhere, exposed as a tool | Hosted elsewhere, exposed as a tool |
| – | Reaching tools outside the platform | Not needed. The tools run inside the agent | MCP (not approved yet), or a custom connector built per tool | MCP (not approved yet), or a ServiceNow integration built per tool |
| – | The agent itself (prompt, tools, limits) | Unchanged | Rebuilt in the platform's builder | Rebuilt in the platform's builder |
| – | Licensing | AWS usage | Copilot Studio metering | Now Assist licence and metering |

So neither alternative avoids the hosting question. Each one moves it.

## Where each alternative is the better choice

- **ServiceNow's agent, for questions that only need ServiceNow.** It already has the data and the user's permissions, with no blocker 1. If most of the value were ticket lookups, this would be the right tool.
- **Copilot, as the place people ask.** Engineers are already in Teams, and sign-in is solved there.

This agent's value is the cross-system part: one question answered from the graph, the index, live Dynatrace data and ServiceNow together. That part is what the alternatives don't provide by themselves.

## The middle path (later)

**This depends on MCP, which is not available yet.** The organisation is still setting up its approved way to use MCP servers (an approved registry). Until that exists, this path is closed, and so is the main way either alternative would reach Dynatrace or the graph.

Once it is open, the hosted agent can be offered *through* an approved platform instead of beside it:

- Copilot Studio can call outside tools over MCP and outside agents over A2A.
- ServiceNow AI agents can call outside MCP servers.
- AgentCore Runtime can serve both protocols.

In that shape the approved platform is the front door and AgentCore is the engine room. It would replace the hosted Flask UI in Phase 2, and removes blocker 4.

The plan doesn't wait for this. Phases 1 to 3 use no MCP, and the front door can be swapped afterwards without changing the agent.

**Not confirmed:** neither vendor documents this exact pairing. How Copilot Studio authenticates to an AgentCore endpoint has to be checked before relying on it.

## Questions to settle first

1. **Is AgentCore itself approved?** Bedrock is already in use, since the laptop version calls it today. AgentCore is a separate service and may need its own approval. If it does, that is a sixth blocker and belongs on the blockers page.
2. **Is there an approved ServiceNow connector for Copilot already?** If so, how does it sign in? The same answer may unblock item 1 here.
3. **Is Now Assist licensed, and are its agents allowed to call outside tools?**
4. **When will MCP be approved, and will the approved registry accept an internally built server?** The middle path depends on both.
5. **Would the platform owners accept this agent behind their front door,** as a tool or an outside agent?

## Sources

- [Copilot Studio: MCP is generally available](https://www.microsoft.com/en-us/microsoft-copilot/blog/copilot-studio/model-context-protocol-mcp-is-now-generally-available-in-microsoft-copilot-studio)
- [Copilot Studio: connect an agent over A2A](https://learn.microsoft.com/en-us/microsoft-copilot-studio/add-agent-agent-to-agent)
- [ServiceNow: MCP client](https://www.servicenow.com/docs/r/intelligent-experiences/enable-ai-experiences/mcp-client.html)
- [ServiceNow: MCP server, MCP client and A2A explained](https://www.servicenow.com/community/now-assist-articles/action-fabric-mcp-server-mcp-client-and-a2a-explained/ta-p/3557794)
- [AgentCore Runtime: A2A support](https://aws.amazon.com/blogs/machine-learning/introducing-agent-to-agent-protocol-support-in-amazon-bedrock-agentcore-runtime/)
- [Dynatrace: connecting its MCP server to Teams with Copilot Studio](https://www.dynatrace.com/news/blog/how-to-connect-dynatrace-mcp-to-microsoft-teams-using-copilot-studio/)
