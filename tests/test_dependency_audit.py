from __future__ import annotations

import json
from datetime import date

import pytest

from scripts.audit_dependencies import AuditPolicyError, evaluate_audit_result


def report(*findings: tuple[str, str]) -> str:
    dependencies = []
    for package, advisory in findings:
        dependencies.append(
            {
                "name": package,
                "version": "1.2.3",
                "vulns": [
                    {
                        "id": advisory,
                        "fix_versions": ["1.2.4"],
                        "aliases": [],
                    }
                ],
            }
        )
    return json.dumps({"dependencies": dependencies, "fixes": []})


def exception_file(tmp_path, text: str):
    path = tmp_path / "exceptions.toml"
    path.write_text(text)
    return path


def valid_exception(package: str = "demo", advisory: str = "GHSA-1234-abcd") -> str:
    return f"""[[exceptions]]
package = "{package}"
advisory = "{advisory}"
owner = "security@example.invalid"
rationale = "No patched release is available to this service."
expires = "2027-01-01"
removal_condition = "Remove after upgrading demo to 1.2.4."
"""


def test_waives_only_an_exact_finding_with_a_current_complete_record(tmp_path) -> None:
    path = exception_file(tmp_path, valid_exception())

    waived = evaluate_audit_result(
        report(("demo", "GHSA-1234-abcd")),
        1,
        path,
        today=date(2026, 12, 5),
    )

    assert waived == [("demo", "GHSA-1234-abcd")]


def test_unlisted_finding_fails_even_when_another_is_waived(tmp_path) -> None:
    path = exception_file(tmp_path, valid_exception())

    with pytest.raises(AuditPolicyError, match="unapproved vulnerability"):
        evaluate_audit_result(
            report(("demo", "GHSA-1234-abcd"), ("other", "CVE-2026-12345")),
            1,
            path,
            today=date(2026, 12, 5),
        )


def test_skipped_dependency_fails_even_if_findings_are_waived(tmp_path) -> None:
    path = exception_file(tmp_path, valid_exception())
    partial_report = json.dumps(
        {
            "dependencies": [
                {
                    "name": "demo",
                    "version": "1.2.3",
                    "vulns": [
                        {
                            "id": "GHSA-1234-abcd",
                            "fix_versions": [],
                            "aliases": [],
                        }
                    ],
                },
                {
                    "name": "unresolved-package",
                    "skip_reason": "Dependency not found on the advisory service.",
                },
            ],
            "fixes": [],
        }
    )

    with pytest.raises(AuditPolicyError, match="skipped"):
        evaluate_audit_result(
            partial_report,
            1,
            path,
            today=date(2026, 12, 5),
        )


@pytest.mark.parametrize(
    ("contents", "audit_output", "exit_code", "error"),
    [
        (
            valid_exception().replace("2027-01-01", "2026-12-05"),
            report(("demo", "GHSA-1234-abcd")),
            1,
            "expired",
        ),
        (
            valid_exception(),
            report(),
            0,
            "stale",
        ),
        (
            valid_exception().replace('owner = "security@example.invalid"\n', ""),
            report(("demo", "GHSA-1234-abcd")),
            1,
            "malformed",
        ),
    ],
)
def test_expired_stale_or_malformed_exception_records_fail_closed(
    tmp_path, contents: str, audit_output: str, exit_code: int, error: str
) -> None:
    path = exception_file(tmp_path, contents)

    with pytest.raises(AuditPolicyError, match=error):
        evaluate_audit_result(
            audit_output,
            exit_code,
            path,
            today=date(2026, 12, 5),
        )


@pytest.mark.parametrize(
    ("audit_output", "exit_code"),
    [("not JSON", 1), (report(), 2), (report(("demo", "GHSA-1234-abcd")), 0)],
)
def test_audit_parse_or_execution_errors_fail_closed(tmp_path, audit_output: str, exit_code: int) -> None:
    path = exception_file(tmp_path, "")

    with pytest.raises(AuditPolicyError, match="audit"):
        evaluate_audit_result(
            audit_output,
            exit_code,
            path,
            today=date(2026, 12, 5),
        )
