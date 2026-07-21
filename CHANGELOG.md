# Changelog

## 1.0.0 - 2026-07-21

- Extracted Commercial Card Advisor into a standalone project and clean Git history.
- Promoted the isolated azd and Terraform deployment to the repository root.
- Included the commercial-card agents, backend, frontend, synthetic datasets, evaluations, and
  shared real-time voice runtime required to build and deploy the application.
- Aligned fresh deployments with managed Azure Voice Live using `gpt-realtime-1.5` and managed
  identity, with `gpt-4o` retained as the Speech Cascade fallback.
- Added standalone deployment contracts, documentation, CI, and public-repository safety checks.