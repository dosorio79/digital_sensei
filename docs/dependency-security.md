# Dependency security checks

Dependabot checks Python packages managed by uv, npm packages in `frontend/`,
and GitHub Actions weekly. Routine minor and patch updates are grouped; major
updates and security updates remain separate.

Pull requests to `dev` and `master` run Dependency Review. It blocks advisories
rated moderate or higher. The Python CI job installs the locked third-party
runtime and development dependencies without installing the repository as an
editable package, then runs `pip-audit` with strict JSON reporting without
synchronizing again. Any audit execution
or parsing error, unlisted advisory, malformed exception, expired exception, or
exception that no longer matches an active finding fails CI.

## Temporary Python audit exceptions

The default exception list in
`.github/dependency-audit-exceptions.toml` is empty. Add an exception only for
one exact package and advisory pair, through a reviewed change. Each record must
include all of these fields:

```toml
[[exceptions]]
package = "package-name"
advisory = "GHSA-xxxx-xxxx-xxxx"
owner = "maintainer@example.com"
rationale = "Why this specific finding cannot be fixed now."
expires = "YYYY-MM-DD"
removal_condition = "Remove after upgrading package-name to a fixed release."
```

The expiry date must be in the future. CI waives only the matching package and
advisory; every other finding still fails. A record is stale and fails CI when
its finding disappears. The owner must remove an exception when the dependency
is fixed, the removal condition is met, or the expiry date arrives. CI output
prints only each waived package and advisory; it does not print audit JSON,
versions, descriptions, or secret-bearing environment data.
