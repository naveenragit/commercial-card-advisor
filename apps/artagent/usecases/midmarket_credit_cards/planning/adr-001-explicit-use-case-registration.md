# ADR-001: Use an Explicit Packaged Use-Case Index

## Status

Accepted for the POC on 2026-07-11.

## Context

The commercial-card vertical contributes YAML agent and scenario roots, tool modules, API routes,
evaluation scenarios, and navigation metadata. Existing registries discover only built-in roots,
and silent duplicate overwrites would make packaged extensions order-dependent.

A generalized plugin manifest would add lifecycle, versioning, and compatibility requirements that
this POC does not need. Conditional router assembly would also conflate packaged registration with
customer exposure and make active-session behavior depend on a refreshable feature flag.

## Decision

Use one typed Python registration descriptor per packaged vertical and one explicit shared index.

- Validate absolute roots, importable tool modules, unique names, API prefixes, and tool names at
  import time before FastAPI router assembly.
- Merge explicit agent and scenario roots through shared loaders with case-insensitive duplicate
  detection and fail-fast parsing for packaged assets.
- Import declared tool modules after built-in tools and verify that every declared tool was added.
- Mount registered API routes unconditionally.
- Evaluate a separate refreshable exposure predicate for navigation discovery and new sessions.
- Keep a scenario cache reset hook for isolated tests.

## Consequences

Adding or removing a vertical is an explicit code review change. Registration is deterministic and
does no network I/O, while exposure can change without rebuilding the router. This is intentionally
not a dynamic plugin system; generalization requires more than one production vertical with a
stable shared contract.