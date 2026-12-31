---
adr: 0015
title: Prefer uv for new Python development tooling
status: Proposed
date: 2026-12-31
tags: [python, uv, rust, toolchain, reproducibility, performance, ci]
related_journal: []
supersedes: []
superseded_by: []
---

# ADR-0015: Prefer uv for new Python development tooling

## Status

**Proposed for engineering adoption.** Owner requested that this direction be recorded in Git; implementation, runtime migration and merge are separate decisions. No package manager, Python version, environment or CI configuration changes are made by this ADR.

## Context

Multi-project development frequently recreates Python environments on Windows, macOS, Linux and CI. Dependency download/resolution, environment drift and duplicated package storage can consume developer time, disk and agent capacity. The goal is reproducibility and lower setup cost, not rewriting Python services in Rust or claiming a faster AI model.

pip is the established Python package installer, with dependency resolution, wheel caching and the platform-specific pip lock command. uv is a Rust-based Python package/project manager with its own resolver, Python/virtual environment management, a shared cache and a cross-platform project lockfile. Astral reports 10–100× speedups on some package-manager workloads, not on every install or on the Python application itself. Cold network, source builds, platform/filesystem and package graphs can dominate; the benchmark is vendor evidence, not a measurement of this portfolio.

## Decision

Prefer uv for **new** Python projects and isolated development, testing and CI environments. Maintain a documented pip-compatible path for existing consumers. Adopt in legacy projects only after a measured, reversible pilot.

- New project: declare Python support and dependencies in pyproject.toml, pin the supported interpreter as appropriate, generate and commit uv.lock, and run an exact locked sync on an isolated environment in CI. Use a pinned, approved uv version in CI rather than floating upgrades.
- Existing project: preserve current Python minimum, hashes, extras, index configuration and constraints. Start with uv pip in a disposable test environment; compare resolved dependencies and behavior before proposing migration to uv project mode. Do not automatically replace requirements.txt, package build metadata, virtualenvs or production interpreters.
- Never use global/system installation, implicit auto-download of a new interpreter, or unsafe alternate package indexes as a shortcut. Explicitly approve the interpreter/source, use existing trusted indexes, and check uv's different default index-resolution behavior. Do not place credentials in git, lockfiles, log outputs or shell history.
- Retain pip entry points where downstream installers, deployment environments or supported platforms require them. uv.lock supplements—not automatically replaces—public packaging compatibility. Export requirements/pylock only if an actual consumer needs them; avoid two independently maintained lock sources.
- Keep caches on the same filesystem as ephemeral environments where practical. Use project-scoped configurable paths, not machine-specific paths. Never remove another running process's environments or caches.
- Rust-native projects retain Cargo and Cargo.lock. uv is for Python utilities, bindings, test harnesses and data tooling, not the Rust build or runtime.

### Portfolio application

| Area | Direction |
|---|---|
| A-Wiki / A-Conductor | First candidate: isolated non-sensitive Python developer and test tooling, preserving supported Python versions. |
| Hermes or other agent runtime | Pilot off the existing runtime; no changes to a live gateway, active job, authentication, shared interpreter or manager. |
| SundayMCP Rust / SunDayType Rust | Keep Cargo; consider uv only for Python QA, bindings and supporting tools. |
| ENV or real-estate web apps | Keep existing JS/TS package manager; only Python backend/analytics tooling is a candidate. |

## Alternatives Considered

1. **Keep pip everywhere:** maximizes legacy compatibility, but requires other tools for environment/project management and consistent locks. Valid fallback.
2. **Replace every pip environment immediately:** simpler standard on paper, but can change resolution, build behavior and break installed services; rejected.
3. **Prefer uv for new projects, verify legacy migration per project (chosen):** captures setup savings while preserving interoperability and reducing operational risk.

## Acceptance gate for a migration pilot

Use the same representative project revision, dependency inputs, trusted package sources, supported Python version and host for both tools. Use two isolated environments and separate cold/warm caches; do not wipe shared caches or touch live environments. Measure at least three repeats per condition and record median, range, peak process-tree memory, disk delta, network/cache state, tool versions, platform, dependency versions/hashes and test/build results.

Illustrative commands only, to be adapted to an already approved disposable environment:

```sh
# Existing pip workflow (baseline, isolated interpreter)
python -m venv .venv-pip
# Use the venv interpreter explicitly and install the existing pinned requirements.
# uv compatibility pilot (explicit supported Python executable/version)
uv venv .venv-uv --python <approved-python>
uv pip install --python <venv-uv-python> -r requirements.txt

# New project with reviewed pyproject.toml and committed uv.lock
uv lock --check
uv sync --locked
uv run --locked pytest
```

On Windows use the explicit venv Scripts interpreter; on POSIX use its bin interpreter. Never run these literally with the angle-bracket placeholders. uv sync is exact by default and may remove unselected packages: use only the approved isolated project environment. For legacy pilots, compare actual dependency manifests and use the same test commands with each explicit interpreter. If interpreter download is not approved, use a preinstalled supported interpreter and disable downloads as appropriate.

Acceptance requires identical intended functional behavior, all relevant tests/builds passing, no new dependency/security regressions, reproducible locked install on supported platforms, and measured improvement in setup time or disk usage without unacceptable peak memory. Any deliberate dependency difference needs separate review. No portfolio benchmark has been run for this ADR; results remain NOT_RUN. A slow or incompatible case keeps pip. Rollback is to the unchanged previous lock/requirements, interpreter and install workflow; discard only the candidate environment after verification. Do not migrate production or shared services from benchmark results alone.

## Consequences

- Expected: faster repeat setup, fewer environment-specific errors, better repeatability and potential cache-space savings. Verify locally; no universal numerical promise.
- Trade-offs: compatibility differences, new tooling/version pin, cross-platform wheels and source builds, cache/filesystem behavior; pip remains supported where needed.
- Not a fix for application throughput, LLM latency, agent quota or sustained runtime memory pressure.

## Revisit Conditions

Reassess after the first measured isolated pilot or if supported Python/platform/index requirements change. Promote beyond draft only after exact review and CI; implement project by project under existing ownership and release gates.

## References

Primary documentation, checked 2026-12-31:

- [Astral uv overview](https://docs.astral.sh/uv/)
- [uv vendor benchmark methodology](https://github.com/astral-sh/uv/blob/main/BENCHMARKS.md)
- [uv pip compatibility](https://docs.astral.sh/uv/pip/compatibility/)
- [uv locking and syncing](https://docs.astral.sh/uv/concepts/projects/sync/)
- [uv caching](https://docs.astral.sh/uv/concepts/cache/)
- [pip dependency resolution](https://pip.pypa.io/en/stable/topics/dependency-resolution/)
- [pip lock](https://pip.pypa.io/en/stable/cli/pip_lock/)
