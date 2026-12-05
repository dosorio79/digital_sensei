from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "sync_dev_after_release.py"


def git(repo: Path, *args: str, input_text: str | None = None) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        input=input_text,
        text=True,
        capture_output=True,
        check=True,
    )
    return result.stdout.strip()


def commit(repo: Path, parent: str | None, filename: str, content: str) -> str:
    (repo / filename).write_text(content)
    git(repo, "add", filename)
    args = ["commit-tree", git(repo, "write-tree")]
    if parent:
        args.extend(["-p", parent])
    return git(repo, *args, input_text="test commit\n")


@pytest.fixture
def repository(tmp_path: Path) -> tuple[Path, str, str, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Release Sync Test")
    git(repo, "config", "user.email", "release-sync@example.invalid")
    dev = commit(repo, None, "base.txt", "base\n")
    git(repo, "update-ref", "refs/heads/dev", dev)
    master = commit(repo, dev, "release.txt", "release\n")
    git(repo, "update-ref", "refs/heads/master", master)
    tree = git(repo, "show", "-s", "--format=%T", master)
    return repo, dev, master, tree


def run_helper(
    repo: Path,
    dev: str,
    master: str,
    tree: str,
    *extra_args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    helper_env = os.environ.copy()
    if env:
        helper_env.update(env)
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--repo",
            str(repo),
            "--expected-dev",
            dev,
            "--expected-master",
            master,
            "--release-tree",
            tree,
            "--dev-ref",
            "refs/heads/dev",
            "--master-ref",
            "refs/heads/master",
            *extra_args,
        ],
        text=True,
        capture_output=True,
        env=helper_env,
    )


def fake_gh(
    tmp_path: Path,
    remote: Path,
    mode: str,
    repository: str = "test-owner/test-repo",
) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, subprocess, sys\n"
        "args = sys.argv[1:]\n"
        "if args[:2] == ['repo', 'view']:\n"
        "    with open(os.environ['GH_TEST_LOG'], 'a', encoding='utf-8') as stream:\n"
        "        stream.write(json.dumps(args) + '\\n')\n"
        "    print(os.environ.get('GH_TEST_REPOSITORY', 'test-owner/test-repo'))\n"
        "    raise SystemExit(0)\n"
        "if args and args[0] == 'api':\n"
        "    log = os.environ['GH_TEST_LOG']\n"
        "    with open(log, 'a', encoding='utf-8') as stream:\n"
        "        stream.write(json.dumps(args) + '\\n')\n"
        "    endpoint = args[1]\n"
        "    fields = []\n"
        "    for index, arg in enumerate(args[:-1]):\n"
        "        if arg in ('-f', '-F'):\n"
        "            fields.append(args[index + 1].split('=', 1))\n"
        "    if endpoint.endswith('/git/commits'):\n"
        "        if os.environ['GH_TEST_MODE'] == 'failure':\n"
        "            print(os.environ['GH_TOKEN'], file=sys.stderr)\n"
        "            raise SystemExit(2)\n"
        "        values = dict((key, value) for key, value in fields if key != 'parents[]')\n"
        "        parents = [value for key, value in fields if key == 'parents[]']\n"
        "        command = ['git', '-c', 'user.name=Release Sync Test', '-c', 'user.email=release-sync@example.invalid', '--git-dir=' + os.environ['GH_TEST_REMOTE'], 'commit-tree', values['tree']]\n"
        "        for parent in parents:\n"
        "            command.extend(['-p', parent])\n"
        "        command.extend(['-m', values['message']])\n"
        "        sha = subprocess.check_output(command, text=True).strip()\n"
        "        print(sha)\n"
        "        raise SystemExit(0)\n"
        "    values = dict(fields)\n"
        "    if os.environ['GH_TEST_MODE'] == 'exists':\n"
        "        subprocess.run(['git', '--git-dir=' + os.environ['GH_TEST_REMOTE'], 'update-ref', values['ref'], values['sha']], check=True)\n"
        "        print(os.environ['GH_TOKEN'], file=sys.stderr)\n"
        "        raise SystemExit(1)\n"
        "    subprocess.run(['git', '--git-dir=' + os.environ['GH_TEST_REMOTE'], 'update-ref', values['ref'], values['sha']], check=True)\n"
        "    print(json.dumps({'ref': values['ref'], 'sha': values['sha']}))\n"
        "    raise SystemExit(0)\n"
        "raise SystemExit(3)\n"
    )
    gh.chmod(0o755)
    return {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "GH_TEST_LOG": str(tmp_path / "gh-calls.jsonl"),
        "GH_TEST_REMOTE": str(remote),
        "GH_TEST_MODE": mode,
        "GH_TEST_REPOSITORY": repository,
        "GH_TOKEN": "test-secret-must-not-be-printed",
    }


def add_github_remote(repo: Path, name: str, remote_path: Path, slug: str) -> None:
    url = f"https://github.com/{slug}.git"
    git(repo, "remote", "add", name, url)
    git(repo, "config", f"url.file://{remote_path}.insteadOf", url)


def test_creates_sync_commit_with_expected_parents_and_release_tree(
    repository: tuple[Path, str, str, str],
) -> None:
    repo, dev, master, tree = repository

    result = run_helper(repo, dev, master, tree)

    assert result.returncode == 0, result.stderr
    sync = result.stdout.strip()
    assert git(repo, "show", "-s", "--format=%P", sync) == f"{dev} {master}"
    assert git(repo, "show", "-s", "--format=%T", sync) == tree
    assert git(repo, "merge-base", "--is-ancestor", dev, sync) == ""
    assert git(repo, "merge-base", "--is-ancestor", master, sync) == ""


def test_refuses_when_dev_head_changed(
    repository: tuple[Path, str, str, str],
) -> None:
    repo, dev, master, tree = repository
    moved_dev = commit(repo, dev, "dev.txt", "new dev\n")
    git(repo, "update-ref", "refs/heads/dev", moved_dev, dev)

    result = run_helper(repo, dev, master, tree)

    assert result.returncode != 0
    assert "dev ref" in result.stderr.lower()
    assert git(repo, "for-each-ref", "--format=%(refname)", "refs/heads/sync") == ""


def test_refuses_when_master_head_changed(
    repository: tuple[Path, str, str, str],
) -> None:
    repo, dev, master, tree = repository
    moved_master = commit(repo, master, "master.txt", "new master\n")
    git(repo, "update-ref", "refs/heads/master", moved_master, master)

    result = run_helper(repo, dev, master, tree)

    assert result.returncode != 0
    assert "master ref" in result.stderr.lower()


def test_refuses_when_release_tree_differs_from_master(
    repository: tuple[Path, str, str, str],
) -> None:
    repo, dev, master, _tree = repository
    wrong_tree = git(repo, "rev-parse", f"{dev}^{{tree}}")

    result = run_helper(repo, dev, master, wrong_tree)

    assert result.returncode != 0
    assert "release tree mismatch" in result.stderr.lower()


def test_refuses_temp_branch_when_remote_dev_head_changed(
    repository: tuple[Path, str, str, str], tmp_path: Path
) -> None:
    repo, dev, master, tree = repository
    remote = tmp_path / "origin.git"
    git(repo, "init", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "origin", f"{dev}:refs/heads/dev", f"{master}:refs/heads/master")
    moved_dev = commit(repo, dev, "remote-dev.txt", "remote moved\n")
    git(repo, "push", "-q", "origin", f"{moved_dev}:refs/heads/dev")

    result = run_helper(repo, dev, master, tree, "--push-temp-branch", "sync/test")

    assert result.returncode != 0
    assert "remote dev head" in result.stderr.lower()
    assert git(repo, "ls-remote", str(remote), "refs/heads/dev").split()[0] == moved_dev
    assert git(repo, "ls-remote", str(remote), "refs/heads/sync/test") == ""


def test_refuses_temp_push_when_remote_master_head_changed(
    repository: tuple[Path, str, str, str], tmp_path: Path
) -> None:
    repo, dev, master, tree = repository
    remote = tmp_path / "origin.git"
    git(repo, "init", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "origin", f"{dev}:refs/heads/dev", f"{master}:refs/heads/master")
    moved_master = commit(repo, master, "remote-master.txt", "remote master moved\n")
    git(repo, "push", "-q", "origin", f"{moved_master}:refs/heads/master")

    result = run_helper(repo, dev, master, tree, "--push-temp-branch", "sync/test")

    assert result.returncode != 0
    assert "remote master head" in result.stderr.lower()
    assert git(repo, "ls-remote", str(remote), "refs/heads/sync/test") == ""


def test_refuses_temp_push_when_target_branch_already_exists(
    repository: tuple[Path, str, str, str], tmp_path: Path
) -> None:
    repo, dev, master, tree = repository
    remote = tmp_path / "origin.git"
    git(repo, "init", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "origin", f"{dev}:refs/heads/dev", f"{master}:refs/heads/master")
    git(repo, "push", "-q", "origin", f"{dev}:refs/heads/sync/test")

    result = run_helper(repo, dev, master, tree, "--push-temp-branch", "sync/test")

    assert result.returncode != 0
    assert "already exists" in result.stderr.lower()
    assert git(repo, "ls-remote", str(remote), "refs/heads/sync/test").split()[0] == dev


def test_refuses_when_create_ref_api_reports_existing_ref(
    repository: tuple[Path, str, str, str], tmp_path: Path
) -> None:
    repo, dev, master, tree = repository
    remote = tmp_path / "origin.git"
    git(repo, "init", "--bare", str(remote))
    add_github_remote(repo, "origin", remote, "test-owner/test-repo")
    git(repo, "push", "-q", "origin", f"{dev}:refs/heads/dev", f"{master}:refs/heads/master")
    env = fake_gh(tmp_path, remote, "exists")

    result = run_helper(repo, dev, master, tree, "--push-temp-branch", "sync/test", env=env)

    assert result.returncode != 0
    assert "github refused to create the temporary ref" in result.stderr.lower()
    assert "test-secret-must-not-be-printed" not in result.stdout + result.stderr
    assert git(repo, "ls-remote", str(remote), "refs/heads/sync/test")


def test_suppresses_auth_output_when_create_ref_api_fails(
    repository: tuple[Path, str, str, str], tmp_path: Path
) -> None:
    repo, dev, master, tree = repository
    remote = tmp_path / "origin.git"
    git(repo, "init", "--bare", str(remote))
    add_github_remote(repo, "origin", remote, "test-owner/test-repo")
    git(repo, "push", "-q", "origin", f"{dev}:refs/heads/dev", f"{master}:refs/heads/master")
    env = fake_gh(tmp_path, remote, "failure")

    result = run_helper(repo, dev, master, tree, "--push-temp-branch", "sync/test", env=env)

    assert result.returncode != 0
    assert "github" in result.stderr.lower()
    assert "test-secret-must-not-be-printed" not in result.stdout + result.stderr
    assert git(repo, "ls-remote", str(remote), "refs/heads/sync/test") == ""


def test_direct_push_option_is_not_available(repository: tuple[Path, str, str, str], tmp_path: Path) -> None:
    repo, dev, master, tree = repository
    remote = tmp_path / "origin.git"
    git(repo, "init", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "origin", f"{dev}:refs/heads/dev", f"{master}:refs/heads/master")

    result = run_helper(repo, dev, master, tree, "--push")

    assert result.returncode == 2
    assert "unrecognized arguments: --push" in result.stderr
    assert git(repo, "ls-remote", str(remote), "refs/heads/dev").split()[0] == dev


def test_pushes_temp_branch_after_validating_both_remote_heads(
    repository: tuple[Path, str, str, str], tmp_path: Path
) -> None:
    repo, dev, master, tree = repository
    remote = tmp_path / "origin.git"
    git(repo, "init", "--bare", str(remote))
    add_github_remote(repo, "origin", remote, "test-owner/test-repo")
    git(repo, "push", "-q", "origin", f"{dev}:refs/heads/dev", f"{master}:refs/heads/master")
    env = fake_gh(tmp_path, remote, "success")

    result = run_helper(repo, dev, master, tree, "--push-temp-branch", "sync/test", env=env)

    assert result.returncode == 0, result.stderr
    sync = result.stdout.strip()
    assert git(repo, "ls-remote", str(remote), "refs/heads/sync/test").split()[0] == sync
    assert git(repo, "ls-remote", str(remote), "refs/heads/dev").split()[0] == dev
    assert git(repo, "ls-remote", str(remote), "refs/heads/master").split()[0] == master
    git(repo, "fetch", "-q", "origin", "refs/heads/sync/test:refs/heads/sync/test")
    assert git(repo, "show", "-s", "--format=%P", sync) == f"{dev} {master}"
    calls = Path(env["GH_TEST_LOG"]).read_text().splitlines()
    assert len(calls) == 3
    view_args, commit_args, ref_args = (json.loads(call) for call in calls)
    assert "--repo" in view_args
    assert view_args[view_args.index("--repo") + 1] == "test-owner/test-repo"
    assert commit_args[:2] == ["api", "repos/test-owner/test-repo/git/commits"]
    assert "--method" in commit_args and commit_args[commit_args.index("--method") + 1] == "POST"
    assert f"tree={tree}" in commit_args
    assert f"parents[]={dev}" in commit_args
    assert f"parents[]={master}" in commit_args
    assert ref_args[:2] == ["api", "repos/test-owner/test-repo/git/refs"]
    assert "--method" in ref_args and ref_args[ref_args.index("--method") + 1] == "POST"
    assert "ref=refs/heads/sync/test" in ref_args
    assert f"sha={sync}" in ref_args


def test_temp_push_targets_selected_remote_repository(repository: tuple[Path, str, str, str], tmp_path: Path) -> None:
    repo, dev, master, tree = repository
    origin = tmp_path / "origin.git"
    upstream = tmp_path / "upstream.git"
    git(repo, "init", "--bare", str(origin))
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", f"{dev}:refs/heads/dev", f"{master}:refs/heads/master")
    git(repo, "init", "--bare", str(upstream))
    upstream_url = "https://github.com/selected-owner/selected-repo.git"
    git(repo, "remote", "add", "upstream", upstream_url)
    git(repo, "config", f"url.file://{upstream}.insteadOf", upstream_url)
    git(repo, "push", "-q", "upstream", f"{dev}:refs/heads/dev", f"{master}:refs/heads/master")
    env = fake_gh(tmp_path, upstream, "success", "selected-owner/selected-repo")

    result = run_helper(
        repo,
        dev,
        master,
        tree,
        "--remote",
        "upstream",
        "--push-temp-branch",
        "sync/selected-remote",
        env=env,
    )

    assert result.returncode == 0, result.stderr
    assert git(repo, "ls-remote", str(upstream), "refs/heads/sync/selected-remote")
    assert git(repo, "ls-remote", str(origin), "refs/heads/sync/selected-remote") == ""
    calls = [json.loads(line) for line in Path(env["GH_TEST_LOG"]).read_text().splitlines()]
    assert "selected-owner/selected-repo" in calls[0]
    assert calls[1][1] == "repos/selected-owner/selected-repo/git/commits"
    assert calls[2][1] == "repos/selected-owner/selected-repo/git/refs"


def test_refuses_when_gh_repository_does_not_match_selected_remote(
    repository: tuple[Path, str, str, str], tmp_path: Path
) -> None:
    repo, dev, master, tree = repository
    remote = tmp_path / "origin.git"
    git(repo, "init", "--bare", str(remote))
    git(repo, "remote", "add", "origin", "https://github.com/selected-owner/selected-repo.git")
    git(repo, "config", f"url.file://{remote}.insteadOf", "https://github.com/selected-owner/selected-repo.git")
    git(repo, "push", "-q", "origin", f"{dev}:refs/heads/dev", f"{master}:refs/heads/master")
    env = fake_gh(tmp_path, remote, "success", "other-owner/other-repo")

    result = run_helper(repo, dev, master, tree, "--push-temp-branch", "sync/test", env=env)

    assert result.returncode != 0
    assert "does not match the selected remote" in result.stderr.lower()
    assert git(repo, "ls-remote", str(remote), "refs/heads/sync/test") == ""
    calls = [json.loads(line) for line in Path(env["GH_TEST_LOG"]).read_text().splitlines()]
    assert len(calls) == 1
    assert all("/git/commits" not in call and "/git/refs" not in call for call in calls)
