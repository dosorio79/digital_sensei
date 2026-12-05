# Deployment

## Recommended V1

Use a single Docker container on Render:

1. Build the React frontend.
2. Copy `frontend/dist` into the runtime image.
3. Run FastAPI with Uvicorn.
4. Serve API and frontend from the same origin.

This keeps hosting simple and avoids cross-origin configuration in production.

Render service configuration lives in root `render.yaml`. It deploys the Docker service from `master`, waits for GitHub Actions checks with `autoDeployTrigger: checksPass`, and uses Render's free web service plan.

Free Render web services cannot attach persistent disks. The app still writes SQLite progress locally, but that data is ephemeral on the free plan and can be lost on redeploy, restart, or spin-down. This is acceptable for a no-cost demo deployment, but not for durable production progress tracking.

Progress uses client-selected `Adulto` and `Criança` labels. These labels are
not accounts or authentication and do not separate remote users' data
privately. The app has no private multi-user data boundary, so do not store
confidential progress here. The current free-plan deployment is a demo and
progress is neither confidential nor durable.

GitHub branch setup is managed separately by Terraform in `infra/github-branch-rules`. Terraform is intentionally limited to branch creation/protection; it does not manage Render.

## Branch And Release Flow

- `dev` is the integration branch.
- `master` is the Render deployment branch (this repository does not use a
  branch named `main`).
- Always create feature and fix branches from the latest `origin/dev`, then open
  PRs into `dev`. Do not start routine work from `master` or an outdated local
  branch.
- Promote integrated changes through a separate release PR from `dev` into
  `master` after the `Test` check passes. GitHub currently enables merge,
  squash, and rebase PR merges repository-wide; however, Terraform requires
  linear history on `master`, so release PRs must use squash or rebase. Use
  squash for releases.
- After a squash release, `dev` and `master` have different commit ancestry.
  Create a two-parent sync commit with first parent `dev`, second parent
  `master`, and the same tree as `master`. Do not merge `master` normally or
  move `dev` directly to `master`, because these actions either create a
  policy-rejected merge or discard `dev` ancestry.

  Fetch and record both expected heads. The helper checks both live remote
  heads and creates the sync commit on a new temporary branch:

```bash
git fetch origin
python scripts/sync_dev_after_release.py \
  --repo . \
  --expected-dev "$(git rev-parse origin/dev)" \
  --expected-master "$(git rev-parse origin/master)" \
  --release-tree "$(git rev-parse 'origin/master^{tree}')" \
  --push-temp-branch "sync/dev-after-release-$(date -u +%Y%m%d%H%M%S)"
```

This mode requires GitHub CLI (`gh`) installed and authenticated for this
repository with permission to create Git objects and refs. `--remote` selects
the Git remote used to validate heads and the GitHub repository that receives
the temporary ref (default: `origin`); its URL must point to `github.com`. The
helper rejects
missing or moved local refs, a mismatched release tree, changed remote heads,
and an existing temporary branch before requesting a GitHub commit object and
using the create-ref API. That API refuses a ref created concurrently after
the initial check. The helper never force-pushes and this mode never updates
`dev`. The Terraform rule requires PRs for `dev`, so do not push directly to or
bypass protection on `dev`. Open a PR from the temporary sync branch and merge
it with a merge commit, not squash or rebase, to retain the sync commit's
ancestry. This adds a wrapper merge commit. Before merging, fetch again and
confirm both `origin/dev` and `origin/master` still match the SHAs used to
create the PR. If either moved, stop: close the stale PR, fetch the new heads,
and recreate the sync commit on a fresh temporary branch. The Terraform
default required check is `Test`; confirm any configured override before
synchronizing.

## Local Docker

```bash
docker build -t digital-sensei .
docker run --rm -p 8000:8000 digital-sensei
```

Open `http://localhost:8000`.

## Hosting Options

- Render: current recommended target, configured through `render.yaml`.
- Fly.io or Railway: possible later alternatives.
- Azure Container Apps: good fit if Azure is preferred.
- Static frontend plus hosted API: possible later, but unnecessary for V1.

## Runtime Data

SQLite progress is stored in `data/digital_sensei.sqlite3` by default. On free Render, this is ephemeral. For durable production progress later, use a paid Render service with a persistent disk mounted at `/app/data` and set `DIGITAL_SENSEI_DB=/app/data/digital_sensei.sqlite3`, or move progress to an external datastore.
