# Security And Quality Improvements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Improve release safety, supply-chain/code risk detection, Python lint/type quality, and privacy clarity without adding unnecessary product infrastructure.

**Architecture:** Keep the existing FastAPI/React application and protected `dev`/`master` branches. Implement repository automation and operational guidance first, add Ruff and scoped mypy checks to local/CI workflows, then clarify app privacy; leave runtime abuse controls conditional.

**Tech Stack:** GitHub Actions, Dependabot, GitHub CodeQL/dependency review, Terraform branch protection, Python/FastAPI, React/Vite, Markdown.

**Spec:** `docs/superpowers/specs/2026-12-05-security-quality-design.md`

## Global Constraints

- `dev` is integration; `master` is the Render deployment branch.
- Keep protected branch history; no force pushes or moving `dev` directly to a squash commit.
- Keep Actions least-privilege and pin third-party actions to full SHAs with version comments.
- Keep dependency installs lockfile-based and preserve current uv checksum verification.
- Keep Ruff and mypy in development tooling only; initially type-check `backend/digital_sensei/`.
- Keep `pip-audit` in development tooling and audit the lockfile-resolved Python runtime and development dependency set in CI.
- Do not add authentication, multi-tenant behavior, persistent hosting, or data deletion policy in this plan.
- Do not expose secret values in CI logs.
- Treat release merge, version/tag creation, and deployment verification as separate actions.

## Review Focus

- A docs-only PR must not fail because a path-filtered security workflow never starts; verify required check behavior before adding branch protection contexts.
- A secret scan match must redact its value from logs and artifacts; test with a dummy canary secret.
- Dependabot groups must not combine security updates in a way that delays actionable vulnerable dependency fixes; inspect generated update PR behavior.
- A remote branch moving during sync must cause a stop before updating `dev`; test expected-head mismatch and non-fast-forward paths.
- Privacy text must not imply learner IDs are authenticated or that Render free-plan SQLite data is durable; review against current app and deployment config.

---

### Task 1: Align release/sync documentation and add a guarded sync helper

**Files:**
- Modify: `docs/deployment.md`
- Modify: `infra/github-branch-rules/README.md`
- Create: `scripts/sync_dev_after_release.py` (or a small shell script if it can safely validate refs and tree identity)
- Test: `tests/test_release_sync.py` (only if implemented as Python); otherwise a documented temporary-ref shell validation

**Interfaces:**
- Consumes: explicit current `dev` SHA, current `master` SHA, release tree SHA.
- Produces: a two-parent sync commit with first parent `dev`, second parent `master`, tree equal to `master`; update must use expected-head and fast-forward-only semantics.

- [ ] Inspect current GitHub repository merge settings and Terraform rules; record the actual supported PR merge method and required checks in both docs.
- [ ] Define a helper interface that accepts repository, expected `dev` SHA, expected `master` SHA, and release tree; reject missing/moved refs or tree mismatch before creating a commit.
- [ ] Add tests for correct parent order/tree, changed `dev` head, changed `master` head, and unsafe ref update refusal.
- [ ] Implement the helper using GitHub API calls or local Git plus a documented protected fast-forward push; never use force.
- [ ] Run the helper tests and validate against temporary refs; verify the resulting sync is a child of both heads.
- [ ] Update deployment and Terraform README instructions to use the helper and state that a release PR is squash-merged while linear history is enforced.

### Task 2: Add dependency update and review automation

**Files:**
- Create: `.github/dependabot.yml`
- Create: `.github/workflows/dependency-review.yml`
- Modify: `pyproject.toml` and `uv.lock` to add dev-only `pip-audit`
- Modify: `.github/workflows/ci.yml` as needed for workflow permissions and SHA pins
- Test: workflow YAML validation and representative PR checks

**Interfaces:**
- Dependabot ecosystems: `uv`/Python, `npm`, and `github-actions`.
- Dependency review: PR base `master` or `dev`; configured severity threshold from the spec's approved policy; minimum `contents: read` and pull-request read permissions.
- Python audit: `pip-audit` checks the lockfile-resolved dependency set and returns actionable vulnerability findings without exposing secrets.

- [ ] Write Dependabot config for the three ecosystems with schedule and conservative grouping for routine updates.
- [ ] Add a dependency-review workflow triggered on PRs to `dev` and `master`, with least privilege and explicit severity policy.
- [ ] Add `pip-audit` to development dependencies and run it against the lockfile-resolved Python environment in CI.
- [ ] Define CI failure behavior for known vulnerabilities and an exception record with package, advisory, owner, rationale, and expiry/removal condition.
- [ ] Pin any introduced actions by full commit SHA and include release-version comments.
- [ ] Validate configuration syntax and inspect the workflow permission set.
- [ ] Confirm security updates are not suppressed by grouping, audit findings are actionable, and docs-only PRs do not receive stuck required checks.

### Task 3: Add CodeQL and secret scanning coverage

**Files:**
- Create: `.github/workflows/codeql.yml`
- Create: `.github/workflows/secret-scan.yml` only if built-in secret scanning/push protection is unavailable
- Modify: `.github/workflows/ci.yml` only for consistent permissions/action pinning

**Interfaces:**
- CodeQL languages: Python and JavaScript/TypeScript using supported GitHub language identifiers.
- Secret scan: dummy canary detection with redacted output; never print or upload matched values.

- [ ] Check repository plan/settings for built-in secret scanning and push protection; record available status before choosing CI fallback.
- [ ] Configure CodeQL for PR, push to `dev`/`master`, and weekly schedule, with read-only code permissions and full-SHA action references.
- [ ] If needed, add secret scanning using a maintained scanner; configure it to fail safely without printing matched values.
- [ ] Validate workflow YAML, effective permissions, action SHAs, and trigger behavior.
- [ ] Run scans on the current code and verify a dummy canary is detected without disclosure; remove the canary fixture afterward.

### Task 4: Make existing workflow permissions and action pins consistent

**Files:**
- Modify: `.github/workflows/ci.yml`
- Modify: `.github/workflows/terraform.yml`
- Modify: `.github/workflows/container-build.yml` only if review finds a gap

**Interfaces:**
- Workflow token default: `contents: read`; grant `pull-requests: read` only for workflows that need PR metadata.
- Actions: immutable full commit SHA plus human-readable version comment.

- [ ] Inventory each action, required token permissions, cache behavior, and whether credentials persist after checkout.
- [ ] Pin remaining actions to verified SHAs and retain established version compatibility.
- [ ] Set explicit least-privilege workflow/job permissions without breaking cache or PR validation.
- [ ] Run workflow syntax/static checks and CI on a PR affecting each workflow.

### Task 5: Add Python lint and type checks

**Files:**
- Modify: `pyproject.toml`
- Modify: `uv.lock`
- Modify: `Makefile`
- Modify: `.github/workflows/ci.yml`
- Test: Ruff and mypy commands against `backend/digital_sensei/` and `tests/`

**Interfaces:**
- Ruff: development dependency, with configured lint and format-check commands.
- mypy: development dependency, explicitly scoped to `backend/digital_sensei/` initially.
- CI runs checks after locked dependency installation; no production dependency changes.

- [ ] Inspect existing Python typing and choose Ruff rules that fit current style without unrelated reformatting.
- [ ] Add Ruff and mypy to the dev dependency set, update `uv.lock`, and configure Ruff in `pyproject.toml`.
- [ ] Run Ruff and mypy locally; fix findings in scope and document any narrow, justified exclusions.
- [ ] Add `make lint`/`make typecheck` targets and invoke them in CI using the locked environment.
- [ ] Verify `uv lock --check`, lint, typecheck, and the existing test suite.

### Task 6: Document the privacy and storage boundary

**Files:**
- Modify: `README.md`
- Modify: `docs/deployment.md`
- Test: link/consistency review against `backend/digital_sensei/progress.py`, `app.py`, and `render.yaml`

**Interfaces:**
- Document only current behavior: client-selected learner labels, no accounts/authentication, SQLite storage, ephemeral free Render storage.

- [ ] Add concise user-facing privacy/storage language to README and deployment guidance.
- [ ] State that learner labels do not provide private separation or authenticated profiles.
- [ ] Review exact claims against the API input validation, SQLite path configuration, and Render service plan.
- [ ] Run `git diff --check` and a documentation consistency review.

### Task 7: Decide whether runtime abuse controls are warranted

**Files:**
- No product file changes unless the trigger is evidenced and separately approved.
- If approved later: exact API/persistence modules and focused tests to be named in a new scoped plan.

**Interfaces:**
- Inputs to decision: observed public request volume, abuse reports, and SQLite row/storage growth.
- Output: documented defer decision or a separate requirement for narrow rate limits/retention.

- [x] Check available request/error and storage-size evidence without enabling new telemetry. The repository has no request/error history, abuse reports, or SQLite row/storage-growth measurements.
- [x] Defer rate limiting and retention automation until such evidence exists; adding them now would add behavior and data-retention policy without an observed need.
- [ ] If evidence crosses the agreed threshold, stop and write a separate spec before changing behavior or deleting stored progress.

## Final Review

- [ ] Cross-check every spec goal and quality attribute against these tasks.
- [ ] Run CI, security workflows, sync helper tests, config validation, and documentation checks appropriate to changed files.
- [ ] Confirm no secret values, unnecessary dependencies, product authentication, or silent data deletion were introduced.
- [ ] Report current branch/check state and deployment separately from code/repository completion.
