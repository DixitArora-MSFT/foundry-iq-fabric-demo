# Coding Agent Instructions

This project is a **Microsoft Foundry hosted agent** — a containerized AI agent that runs in [Foundry Agent Service](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/hosted-agents). The platform handles containerization, hosting, security, scaling, and observability so you can focus on agent logic.

## Key files

- `Dockerfile` — container definition

## Development workflow

### Preserve the working checkpoint

- Read [the working-baseline checklist](docs/WORKING-BASELINE.md) before implementing enhancements.
- Keep the tag `baseline-working-demo-2026-10-17` unchanged. Use a separate `feature/<name>` branch for each enhancement; do not overwrite or discard unrelated work.
- Do not resume paused services, deploy, or run billed cloud tests without explicit approval.
- A Git checkpoint does not restore live Azure or Fabric data, permissions, or configuration. Before changing those surfaces, record the previous configuration and obtain an appropriate data backup or use isolated test items. Preserve the baseline agent versions and Fabric items.
- Update the checklist with evidence and limitations when a feature passes its acceptance checks. Create a new milestone tag only after validation; do not mark planned work as complete.
- Recover code using a separate worktree or a reviewed revert of the specific feature commits, not a destructive reset.

The **Azure Developer CLI (`azd`)** manages the full lifecycle:

```bash
azd ai agent run                           # Run locally on http://localhost:8088
azd ai agent invoke --local "your message" # Test the local agent
azd deploy                                 # Deploy to Foundry
azd ai agent invoke "your message"         # Invoke the deployed agent
```

## Microsoft Foundry Skill

This project was built with the microsoft-foundry skill. Before working on or answering questions about Foundry agents, read the microsoft-foundry skill first.

Install the **Microsoft Foundry Skill** for guided deployment, evaluation, and troubleshooting workflows.

Direct install (preferred, works with any coding agent):

```bash
npx skills add https://github.com/microsoft/azure-skills --skill microsoft-foundry
```

Or install the Azure Skills Plugin:

- **Copilot CLI**: `/plugin marketplace add microsoft/azure-skills` then `/plugin install azure@azure-skills`
- **Claude Code**: `/plugin install azure@claude-plugins-official`

Then ask naturally, e.g. `Use the Microsoft Foundry Skill to deploy this agent.`

## References

- [Hosted agents overview](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/hosted-agents)
- [Microsoft Foundry Skill](https://learn.microsoft.com/en-us/azure/foundry/how-to/develop/use-microsoft-foundry-skill)