#!/usr/bin/env python3
"""Run pip-audit and apply exact, time-limited TOML exceptions."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tomllib
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


class AuditPolicyError(Exception):
    """An audit report or exception record did not satisfy policy."""


REQUIRED_EXCEPTION_FIELDS = {
    "package",
    "advisory",
    "owner",
    "rationale",
    "expires",
    "removal_condition",
}


def _read_exceptions(path: Path, today: date) -> dict[tuple[str, str], date]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as error:
        raise AuditPolicyError("exception file is missing or malformed") from error

    if set(data) - {"exceptions"}:
        raise AuditPolicyError("exception file contains unsupported fields")

    records = data.get("exceptions", [])
    if not isinstance(records, list):
        raise AuditPolicyError("exceptions must be a TOML array of tables")

    exceptions: dict[tuple[str, str], date] = {}
    for record in records:
        if not isinstance(record, dict) or set(record) != REQUIRED_EXCEPTION_FIELDS:
            raise AuditPolicyError("exception record is malformed or incomplete")

        for field in REQUIRED_EXCEPTION_FIELDS - {"expires"}:
            value = record[field]
            if (
                not isinstance(value, str)
                or not value.strip()
                or value != value.strip()
            ):
                raise AuditPolicyError(f"exception {field} must be a non-empty string")

        expiry_text = record["expires"]
        if not isinstance(expiry_text, str):
            raise AuditPolicyError("exception expires must be an ISO date")
        try:
            expiry = date.fromisoformat(expiry_text)
        except ValueError as error:
            raise AuditPolicyError("exception expires must be an ISO date") from error
        if expiry.isoformat() != expiry_text:
            raise AuditPolicyError("exception expires must use YYYY-MM-DD")
        if expiry <= today:
            raise AuditPolicyError("exception is expired")

        key = (record["package"], record["advisory"])
        if key in exceptions:
            raise AuditPolicyError("duplicate package/advisory exception")
        exceptions[key] = expiry
    return exceptions


def _read_findings(output: str) -> list[tuple[str, str]]:
    try:
        report: Any = json.loads(output)
    except json.JSONDecodeError as error:
        raise AuditPolicyError("pip-audit returned invalid JSON") from error
    if not isinstance(report, dict) or set(report) != {"dependencies", "fixes"}:
        raise AuditPolicyError("pip-audit JSON has an unexpected structure")
    dependencies = report["dependencies"]
    fixes = report["fixes"]
    if not isinstance(dependencies, list) or not isinstance(fixes, list) or fixes:
        raise AuditPolicyError("pip-audit JSON has an unexpected structure")

    findings: list[tuple[str, str]] = []
    for dependency in dependencies:
        if not isinstance(dependency, dict):
            raise AuditPolicyError("pip-audit JSON has an unexpected structure")
        if "skip_reason" in dependency:
            raise AuditPolicyError("pip-audit skipped a dependency")
        package = dependency.get("name")
        vulnerabilities = dependency.get("vulns")
        if (
            not isinstance(package, str)
            or not package
            or not isinstance(dependency.get("version"), str)
            or not isinstance(vulnerabilities, list)
        ):
            raise AuditPolicyError("pip-audit JSON has an unexpected structure")
        for vulnerability in vulnerabilities:
            if not isinstance(vulnerability, dict):
                raise AuditPolicyError("pip-audit JSON has an unexpected structure")
            advisory = vulnerability.get("id")
            if not isinstance(advisory, str) or not advisory:
                raise AuditPolicyError("pip-audit JSON has an unexpected structure")
            findings.append((package, advisory))
    return findings


def evaluate_audit_result(
    output: str,
    returncode: int,
    exception_path: Path,
    *,
    today: date | None = None,
) -> list[tuple[str, str]]:
    """Validate audit JSON and return the exact findings waived by policy."""
    current_day = today or datetime.now(timezone.utc).date()
    findings = _read_findings(output)
    if (
        returncode not in (0, 1)
        or (returncode == 0 and findings)
        or (returncode == 1 and not findings)
    ):
        raise AuditPolicyError("pip-audit failed or returned an inconsistent status")

    exceptions = _read_exceptions(exception_path, current_day)
    finding_set = set(findings)
    stale = set(exceptions) - finding_set
    if stale:
        package, advisory = sorted(stale)[0]
        raise AuditPolicyError(f"stale exception: {package} {advisory}")

    unapproved = finding_set - set(exceptions)
    if unapproved:
        package, advisory = sorted(unapproved)[0]
        raise AuditPolicyError(f"unapproved vulnerability: {package} {advisory}")
    return sorted(finding_set)


def run_audit() -> tuple[str, int]:
    try:
        result = subprocess.run(
            ["pip-audit", "--format=json", "--strict", "--progress-spinner=off"],
            text=True,
            capture_output=True,
            check=False,
        )
    except (OSError, UnicodeError) as error:
        raise AuditPolicyError("pip-audit could not be executed") from error
    return result.stdout, result.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--exceptions",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / ".github"
        / "dependency-audit-exceptions.toml",
    )
    args = parser.parse_args(argv)

    try:
        output, returncode = run_audit()
        waived = evaluate_audit_result(output, returncode, args.exceptions)
    except AuditPolicyError as error:
        print(f"Dependency audit failed: {error}", file=sys.stderr)
        return 1

    if waived:
        for package, advisory in waived:
            print(f"Waived vulnerability: {package} {advisory}")
    else:
        print("No known vulnerabilities found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
