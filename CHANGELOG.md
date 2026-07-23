# Changelog

## 1.0.0 - 2026-07-21

- Extracted Commercial Card Advisor into a standalone project and clean Git history.
- Promoted the isolated azd and Terraform deployment to the repository root.
- Included the commercial-card agents, backend, frontend, synthetic datasets, evaluations, and
  shared real-time voice runtime required to build and deploy the application.
- Configured Azure Voice Live BYOM to use the Foundry-hosted `gpt-realtime-2.1` deployment with
  managed identity, with `gpt-4o` retained as the alternate Speech Cascade model.
- Added standalone deployment contracts, documentation, CI, and public-repository safety checks.