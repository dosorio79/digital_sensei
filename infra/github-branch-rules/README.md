# GitHub Branch Rules Terraform

This Terraform root module manages GitHub branch setup only:

- Creates `dev` from `master` if it does not already exist.
- Protects `master`.
- Protects `dev`.
- Requires the `Test` status check by default before protected-branch merges;
  `required_status_check_contexts` can override this value.
- Requires pull requests for `master` and `dev`, with zero required approvals
  by default for solo-project use.
- Requires linear history on `master` and permits merge commits on `dev`.

Render deployment is intentionally managed by root `render.yaml`, not Terraform.

The GitHub Actions workflow validates this Terraform module, but it does not apply it. Applying from CI should wait until a remote Terraform backend is configured, otherwise state would be lost between workflow runs.

## Required Secret

Set this in the environment where Terraform runs:

```bash
export GITHUB_TOKEN=...
```

The token must have repository administration permission so the GitHub provider can create `dev` and manage branch protection rules. In GitHub Actions, use a PAT stored as `GH_TERRAFORM_TOKEN`; the default `GITHUB_TOKEN` is usually not enough for branch protection.

For local convenience, copy `.env.example` to `.env` and source it before running Terraform:

```bash
cp .env.example .env
$EDITOR .env
set -a
. ./.env
set +a
```

`.env` is ignored by git and must never be committed.

## Local Usage

```bash
cd infra/github-branch-rules
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform plan
terraform apply
```

If `dev` already exists before the first apply, import it instead of letting Terraform create it:

```bash
terraform import github_branch.dev digital_sensei:dev
```

Do not commit `terraform.tfvars` or Terraform state files.

## Sync Workflow

Always branch new work from the latest `origin/dev`. Do not branch from
`master` or an outdated local branch:

```bash
git fetch origin
git switch -c feature/my-change origin/dev
```

Open PRs from feature branches into `dev`. After integration and required checks,
open a separate release PR from `dev` into `master` (`master` is production in
this repository; there is no `main` branch).

After a release PR is merged into `master`, sync `dev` without rewriting history:

```bash
git fetch origin
python scripts/sync_dev_after_release.py \
  --repo . \
  --expected-dev "$(git rev-parse origin/dev)" \
  --expected-master "$(git rev-parse origin/master)" \
  --release-tree "$(git rev-parse 'origin/master^{tree}')" \
  --push-temp-branch "sync/dev-after-release-$(date -u +%Y%m%d%H%M%S)"
```

GitHub currently enables merge commits, squash, and rebase repository-wide.
Because `master` requires linear history, merge the release PR with squash (or
rebase); the release process uses squash. `Test` is the Terraform default
required check. The GitHub connection could not read either branch's live
protection details, so this guidance relies on the checked-in Terraform rules.

The helper checks the fetched and live remote `dev` and `master` heads against
the supplied SHAs, verifies the release tree equals `master`, creates a commit
with parents ordered as `dev`, then `master`, and creates the temporary ref
through GitHub's create-ref API. This mode requires GitHub CLI (`gh`) installed
and authenticated for this repository with permission to create Git objects
and refs. The API rejects a temporary ref created concurrently after the
helper's initial existence check. `--remote` selects both the remote used to
validate heads and the GitHub repository receiving the temporary ref (default:
`origin`); the selected remote URL must point to `github.com`. It never
force-pushes and never updates `dev`. The Terraform rule requires PRs for
`dev`, so open a PR from the
temporary sync branch and merge it with a merge commit (not squash or rebase)
to retain the sync commit's ancestry. This adds a wrapper merge commit. Before
merging, fetch again and confirm `origin/dev` and `origin/master` still match
the SHAs used for the PR. If either moved, stop, close the stale PR, fetch the
new heads, and create a fresh sync commit on a new temporary branch. Confirm
the required check before merging.
