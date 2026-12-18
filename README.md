# Foundry IQ + Fabric fictional HR demo

A Microsoft Foundry hosted agent with managed web search, code interpreter and an enterprise knowledge-base MCP tool; a separate authenticated Live HR route retrieves from a Fabric Data Agent over the committed fictional HR fixture.

## Start here

**[Customer setup guide](docs/SETUP.md)** covers cloning this public source, prerequisites, a fresh subscription/environment, infrastructure, knowledge ingestion, agent deployment, Fabric, Entra sign-in and chat deployment, validation and cleanup. This is a staged, approval-gated setup, **not a certified one-command deployment**. New infrastructure has been checked offline only; successful provisioning does not prove end-to-end cloud behavior.

```text
Enterprise briefing: browser -> chat managed identity -> hosted agent -> toolbox
                                                              -> knowledge base / web / code
Live HR: signed-in browser -> EasyAuth chat -> Foundry IQ -> Fabric Data Agent -> Lakehouse
                         delegated user token + separate service managed identity
```

- `scripts\bootstrap.ps1` prints a deterministic fresh-resource plan; only `-Apply` creates infrastructure and scoped RBAC. It never signs in, installs tools, deploys the agent, or runs a smoke query.
- `scripts\load_demo_env.ps1` loads an explicitly selected azd environment and binds Fabric IDs to matching deployment state, not sample IDs.
- `infra\bootstrap.bicep` creates Foundry/project/models and serverless Search **before** knowledge sources, toolbox and hosted-agent deployment.
- `infra\chat.bicep` optionally creates a billed Linux B1 web app with managed identity and fail-closed authentication; Entra registration/consent is a separate required step.
- Public endpoints with Entra and scoped RBAC are used. Private networking, production HR authorization/RLS, Work IQ and real HR-system ingestion are **not** deployed.

The fixture has **5,000 employees, 2,980 active employees and 2,000 synthetic High/Critical risk flags** across 50 tables. Ten curated tables ground the Data Agent. Synthetic flags are not predictions and must not drive employment decisions. Verify answers against persisted SQL and citations.

## Historical baseline

This public copy starts with fresh Git history. The tag `baseline-working-demo-2026-10-17` and historical commit IDs belong to the original enterprise repository and are not included here. The [working-baseline checklist](docs/WORKING-BASELINE.md) and [original operations README](docs/BASELINE-OPERATIONS.md) retain dated validation/recovery evidence and historical resource references. Those services were intentionally paused; these documents are not current availability checks or authorization to restart them. Use the customer setup guide for a new environment; its defaults never target those resources.
