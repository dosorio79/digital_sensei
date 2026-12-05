# Security And Quality Improvements Design

## Intent

Reduce avoidable supply-chain and release-process risk in Digital Sensei, and
make the app's local learner-progress privacy boundary clear. The app is a small
FastAPI/React demo deployed as one Render Docker service; safeguards should fit
that scale and avoid unnecessary infrastructure or user friction.

## Current State

- CI checks the Python lockfile, uses checksum-verified pinned uv, and runs
  backend/frontend tests and a frontend build.
- A separate PR workflow builds the runtime image and smoke-imports the app.
- The container installs Python runtime dependencies from `uv.lock` and verifies
  the downloaded uv archive against architecture-specific SHA-256 digests.
- Terraform protects `master` and `dev`; `master` requires linear history and
  currently requires the `Test` status check. GitHub rejected a merge-commit PR
  merge during the December 2026 release; the release was squash-merged and
  `dev` was synchronized with an ancestry-preserving two-parent commit.
- The app has no accounts. `adulto` and `crianca` are client-selected labels,
  progress is stored in SQLite, and the free Render plan's storage is ephemeral.
- No Dependabot, dependency review, CodeQL, or secret-scanning workflow was found
  in the repository files inspected for this proposal.

## Goals

1. Keep documented release and sync procedures consistent with actual GitHub
   branch policy, preserving `dev` ancestry and requiring checks.
2. Detect dependency vulnerabilities and risky code changes with maintainable,
   low-noise repository automation, plus consistent Python lint and type checks.
3. Explicitly document that learner labels are not accounts or access controls,
   and describe where progress data is stored and lost.
4. Establish a threshold for adding runtime abuse controls only if deployment
   exposure or observed abuse justifies them.

## Non-goals

- Adding authentication, multi-tenant access control, durable cloud persistence,
  a database service, paid hosting, or user accounts.
- Adding telemetry, analytics, new personal-data collection, or invasive content
  moderation.
- Pinning application container base images by digest in this iteration. Their
  current digests have not yet been verified against the registry.
- Changing the educational content or frontend behavior.

## Approaches Considered

### A. Keep linear history and document a safe sync (recommended)

Keep the current protected-branch model. Require linear history on `master`,
keep promotion as a squash/rebase PR, and sync `dev` with a two-parent commit
whose tree matches the release. Advance `dev` only by a checked fast-forward.
This matches current GitHub behavior and preserves ancestry, though sync requires
careful tooling or a GitHub Git Data API operation.

### B. Enable merge commits on protected branches

Change repository merge settings and Terraform branch policy so the documented
normal merge flow works. This is straightforward for release ancestry but
conflicts with the current `master` linear-history policy and repository-level
merge-method setting. It would require explicit policy changes and validation.

### C. Replace the branch strategy

Move to a single protected trunk or make all work PRs target `master`. This
removes the dev/master synchronization problem but is a larger team workflow
change with no immediate product benefit.

**Recommendation:** Approach A. It makes operational guidance accurate without
changing branch protections or introducing a new branching model.

## Proposed Work

### 1. Release process consistency

- Update `docs/deployment.md` and `infra/github-branch-rules/README.md` to state
  the actual linear-history/squash release policy and the safe post-release sync
  procedure.
- Provide a small script or precise runbook for creating the two-parent sync
  commit and moving `dev` with an expected-head fast-forward. It must refuse if
  either remote head changed, the release tree differs, or the update is not a
  fast-forward. It must never force-push.
- Keep `master` protected and require the existing `Test` check. Confirm whether
  the container check should become a required check for changes that affect the
  image; do not make a path-filtered check globally required unless it reports a
  successful skipped state on all PRs.

### 2. Dependency and code security automation

- Add Dependabot updates for Python/uv, npm, and GitHub Actions, grouped to avoid
  excessive routine PRs while allowing security updates to surface promptly.
- Add dependency review to pull requests with minimal permissions and a
  documented severity threshold; do not block unrelated application work on
  unsupported ecosystems.
- Add `pip-audit` as a development tool and audit locked Python dependencies in
  CI. Define an explicit policy for actionable vulnerabilities and documented
  exceptions; Dependabot update PRs are not a substitute for this audit.
- Add CodeQL for the Python and JavaScript/TypeScript code where supported, with
  least-privilege token permissions and a scheduled scan.
- Check GitHub repository configuration for built-in secret scanning and push
  protection. If unavailable on the plan, use a small CI secret scan without
  printing matched secret values.
- Pin the remaining third-party workflow actions to full SHAs, retaining
  upstream version comments. Explicitly set `contents: read` at workflow/job
  scope and add permissions only where needed.
- Keep existing uv checksum verification and locked-install behavior.

### 3. Python lint and type quality gates

- Add Ruff as a development tool for Python linting and formatting checks, using
  focused rules aligned with the existing code style.
- Add mypy as a development tool and run it initially against
  `backend/digital_sensei/`. Define an explicit configuration and resolve
  findings rather than silencing broad categories.
- Run both tools in CI on Python changes. Keep type coverage scope explicit and
  expand only when the current backend passes reliably.
- Do not add typing-only runtime dependencies or use `Any`/ignore directives as
  a blanket escape hatch.

### 4. Privacy and data boundary

- Document in the README and deployment docs that progress records are stored in
  the service's local SQLite database, learner IDs are labels rather than
  authenticated profiles, there is no private separation between remote users,
  and free-plan storage is ephemeral.
- State that the current deployment is suitable for a demo, not confidential or
  durable progress records. Avoid promising that a browser-selected learner
  label provides privacy.
- Add no product authentication or data-model changes in this work.

### 5. Conditional runtime protections

- Defer rate limiting and retention automation until there is evidence of abuse,
  meaningful public traffic, or unacceptable database growth.
- If that threshold is reached, measure request volume and stored row growth
  first, then propose narrow limits for write endpoints and a user-visible,
  documented retention policy. Do not silently delete learner progress.

## Quality Attributes

- Automation uses least privilege, immutable action references, lockfile-based
  installs, and bounded execution time.
- Python lint and type checks have explicit, maintainable scope and pass in local
  development and CI.
- Security tooling must fail with actionable output but must not disclose secret
  values in logs.
- The sync procedure must be idempotent or safely stop when refs move; it must
  preserve both parent histories and the release tree.
- Documentation must distinguish app behavior, repository policy, and Render
  hosting limitations.

## Validation

- Validate Dependabot YAML and workflow syntax; inspect each workflow's effective
  permissions and action references.
- Run `pip-audit` against the locked Python dependency set and verify the CI
  failure/exception policy with a controlled test fixture or isolated invocation.
- Run Ruff lint/format checks and mypy over the configured backend scope both
  locally and in CI.
- Run repository CI and the dependency review/CodeQL workflows on a representative
  PR; confirm expected behavior for docs-only and dependency-only changes.
- Exercise the sync procedure against temporary local refs, checking parent
  SHAs, tree equality, refusal on changed heads, and fast-forward-only update.
- Review privacy copy against actual SQLite configuration and Render plan.
- Do not claim production deployment or secret scanning is active without direct
  GitHub/Render configuration evidence.

## Rollout

Land the release-process documentation and sync helper first. Add dependency and
code security automation in a separate reviewable change. Add privacy copy in a
separate documentation change. Keep conditional runtime protections out of scope
unless their trigger is met and separately approved.
