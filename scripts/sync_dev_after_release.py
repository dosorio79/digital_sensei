#!/usr/bin/env python3
"""Create a two-parent post-release sync commit and optionally a temporary ref."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit


class SyncError(Exception):
    """An expected precondition for a safe release sync was not met."""


def git(repo: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        capture_output=True,
        check=False,
    )
    if check and result.returncode:
        message = result.stderr.strip() or result.stdout.strip()
        raise SyncError(message)
    return result.stdout.strip()


def current_commit(repo: Path, ref: str, label: str) -> str:
    try:
        return git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}")
    except SyncError as error:
        raise SyncError(f"{label} ref {ref!r} is missing or is not a commit") from error


def check_remote_head(repo: Path, remote: str, branch: str, expected: str) -> None:
    output = git(repo, "ls-remote", "--refs", remote, f"refs/heads/{branch}")
    actual = output.split(maxsplit=1)[0] if output else None
    if actual != expected:
        found = actual if actual else "missing"
        raise SyncError(f"remote {branch} head changed: expected {expected}, found {found}")


def check_remote_branch_absent(repo: Path, remote: str, branch: str) -> None:
    output = git(repo, "ls-remote", "--refs", remote, f"refs/heads/{branch}")
    if output:
        raise SyncError(f"temporary branch {branch!r} already exists on {remote}")


def gh(repo: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["gh", *args],
            cwd=repo,
            text=True,
            capture_output=True,
            check=False,
        )
    except FileNotFoundError as error:
        raise SyncError("GitHub CLI 'gh' is required for temporary branch creation") from error
    if result.returncode:
        raise SyncError(
            "GitHub CLI request failed; check gh authentication and repository access "
            f"(exit status {result.returncode})"
        )
    return result.stdout.strip()


def repository_for_remote(repo: Path, remote: str) -> str:
    try:
        configured_urls = git(repo, "config", "--get-all", f"remote.{remote}.url")
    except SyncError as error:
        raise SyncError(f"selected remote {remote!r} has no configured URL") from error
    urls = configured_urls.splitlines()
    if len(urls) != 1:
        raise SyncError(f"selected remote {remote!r} must have exactly one fetch URL")

    url = urls[0]
    if "://" in url:
        parsed = urlsplit(url)
        host = parsed.hostname
        path = parsed.path
    else:
        match = re.fullmatch(r"(?:[^@/]+@)?([^:/]+):(.+)", url)
        host, path = match.groups() if match else (None, "")
    if not host or host.lower() != "github.com":
        raise SyncError("selected remote must point to a github.com repository")

    path = path.strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", path):
        raise SyncError("selected remote URL must identify an owner/repository path")
    return path


def gh_repository(repo: Path, remote: str) -> str:
    selected_repository = repository_for_remote(repo, remote)
    reported_repository = gh(
        repo,
        "repo",
        "view",
        "--repo",
        selected_repository,
        "--json",
        "nameWithOwner",
        "--jq",
        ".nameWithOwner",
    )
    if reported_repository.lower() != selected_repository.lower():
        raise SyncError("gh repository does not match the selected remote")
    return selected_repository


def create_remote_branch(repo: Path, remote: str, branch: str, tree: str, dev: str, master: str) -> str:
    repository = gh_repository(repo, remote)
    remote_commit = gh(
        repo,
        "api",
        f"repos/{repository}/git/commits",
        "--method",
        "POST",
        "-f",
        "message=chore: sync dev after release",
        "-f",
        f"tree={tree}",
        "-F",
        f"parents[]={dev}",
        "-F",
        f"parents[]={master}",
        "--jq",
        ".sha",
    )
    if not re.fullmatch(r"[0-9a-f]{40,64}", remote_commit):
        raise SyncError("GitHub returned an invalid sync commit SHA")

    # GitHub's create-ref endpoint is create-only: it rejects a branch that
    # appeared after our absence check instead of advancing it.
    try:
        gh(
            repo,
            "api",
            f"repos/{repository}/git/refs",
            "--method",
            "POST",
            "-f",
            f"ref=refs/heads/{branch}",
            "-f",
            f"sha={remote_commit}",
        )
    except SyncError as error:
        raise SyncError(
            "GitHub refused to create the temporary ref; it may already exist or repository access was denied"
        ) from error
    return remote_commit


def make_sync_commit(
    repo: Path,
    expected_dev: str,
    expected_master: str,
    release_tree: str,
    dev_ref: str,
    master_ref: str,
    remote: str | None,
) -> str:
    dev = current_commit(repo, dev_ref, "dev")
    if dev != expected_dev:
        raise SyncError(f"dev ref changed: expected {expected_dev}, found {dev}")

    master = current_commit(repo, master_ref, "master")
    if master != expected_master:
        raise SyncError(f"master ref changed: expected {expected_master}, found {master}")

    try:
        actual_tree = git(repo, "rev-parse", "--verify", f"{release_tree}^{{tree}}")
    except SyncError as error:
        raise SyncError(f"release tree {release_tree!r} is missing or is not a tree") from error
    master_tree = git(repo, "rev-parse", "--verify", f"{master}^{{tree}}")
    if actual_tree != release_tree or master_tree != release_tree:
        raise SyncError("release tree mismatch: supplied tree must exist and equal master tree")

    if remote:
        check_remote_head(repo, remote, "dev", expected_dev)
        check_remote_head(repo, remote, "master", expected_master)

    return git(
        repo,
        "commit-tree",
        release_tree,
        "-p",
        dev,
        "-p",
        master,
        "-m",
        "chore: sync dev after release",
    )


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--repo", type=Path, required=True, help="local Git repository")
    parser.add_argument("--expected-dev", required=True, help="expected dev commit SHA")
    parser.add_argument("--expected-master", required=True, help="expected master commit SHA")
    parser.add_argument("--release-tree", required=True, help="release tree SHA from master")
    parser.add_argument("--dev-ref", default="refs/remotes/origin/dev")
    parser.add_argument("--master-ref", default="refs/remotes/origin/master")
    parser.add_argument(
        "--push-temp-branch",
        metavar="BRANCH",
        help="create a new sync/* GitHub ref after validating both remote heads",
    )
    parser.add_argument(
        "--remote",
        default="origin",
        help="remote used to validate heads and select the GitHub API repository",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    repo = args.repo.resolve()
    if not repo.is_dir():
        print(f"repository does not exist: {repo}", file=sys.stderr)
        return 2
    temp_ref = None
    if args.push_temp_branch:
        temp_ref = f"refs/heads/{args.push_temp_branch}"
        if not args.push_temp_branch.startswith("sync/"):
            print("temporary branch must be under sync/", file=sys.stderr)
            return 2
        try:
            git(repo, "check-ref-format", temp_ref)
        except SyncError:
            print(f"invalid temporary branch: {args.push_temp_branch}", file=sys.stderr)
            return 2

    try:
        remote_to_check = args.remote if temp_ref else None
        if temp_ref:
            check_remote_branch_absent(repo, args.remote, args.push_temp_branch)
        sync = make_sync_commit(
            repo,
            args.expected_dev,
            args.expected_master,
            args.release_tree,
            args.dev_ref,
            args.master_ref,
            remote_to_check,
        )
        if temp_ref:
            # The create-ref API rejects a concurrently created target branch.
            # This mode never updates dev and never uses a force option.
            sync = create_remote_branch(
                repo,
                args.remote,
                args.push_temp_branch,
                args.release_tree,
                args.expected_dev,
                args.expected_master,
            )
        print(sync)
        return 0
    except SyncError as error:
        print(f"release sync refused: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
