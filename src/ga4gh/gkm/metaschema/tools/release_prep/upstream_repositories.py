"""Resolve one immediate upstream product to a reachable Git release tag."""

import subprocess
import sys
from pathlib import Path

import semver


def run_git(repo: Path, *args: str) -> str:
    """Run Git in a product or submodule checkout.

    :param repo: Working directory.
    :param args: Git subcommand and arguments.
    :return: Standard output without the final newline.
    :raises subprocess.CalledProcessError: If Git exits unsuccessfully.
    :raises OSError: If the command cannot start.
    """
    # Git diagnostics may contain a credential-bearing remote URL. Keep them
    # out of release logs and report the failed operation through the CLI.
    return subprocess.run(["git", *args], cwd=repo, check=True, text=True, capture_output=True).stdout.rstrip("\n")


def validate_worktree(repo: Path, fail_on_dirty: bool) -> None:
    """Report staged, unstaged, and untracked changes before a release.

    :param repo: Working tree to inspect.
    :param fail_on_dirty: Stop if changes are present.
    :raises ValueError: If a clean checkout was requested and changes exist.
    :raises subprocess.CalledProcessError: If Git cannot inspect the checkout.
    """
    if not run_git(repo, "status", "--porcelain"):
        return

    message = f"Uncommitted changes in {repo}"
    if fail_on_dirty:
        raise ValueError(message)
    print(f"Warning: {message}", file=sys.stderr)


def select_release_tag(tags: list[str], requested: str | None) -> str:
    """Select an exact tag or the highest semantic version reachable from a branch.

    :param tags: Tag names reported by Git for the selected branch.
    :param requested: Optional exact tag name, including any leading v.
    :return: Original Git tag name.
    :raises ValueError: If the requested tag is unreachable or no version tag exists.
    """
    if requested is not None:
        if requested not in tags:
            raise ValueError(f"Tag {requested!r} is not reachable from the selected upstream branch")
        return requested

    # Lexical sorting places v1.9.0 after v1.10.0. Keep the original spelling
    # for checkout while comparing the versions, including ballot prereleases.
    candidates = [
        (semver.Version.parse(tag.removeprefix("v")), tag)
        for tag in tags
        if semver.Version.is_valid(tag.removeprefix("v"))
    ]
    if not candidates:
        raise ValueError("No semantic version tags reachable from the selected upstream branch")
    return max(candidates)[1]


def prepare_upstream_repository(
    repo: Path,
    branch: str | None,
    current: bool,
    tag: str | None,
    validate: bool,
    fail_on_dirty: bool,
) -> None:
    """Resolve an upstream release and optionally check it out without staging changes.

    :param repo: Product repository root.
    :param branch: New upstream tracking branch, if supplied.
    :param current: Use the branch already recorded in .gitmodules.
    :param tag: Exact tag to select, or None to select the highest release.
    :param validate: Use only local refs and leave both working trees unchanged.
    :param fail_on_dirty: Require the upstream worktree to be clean.
    :raises ValueError: If the dependency, branch, or tag is missing or ambiguous.
    :raises subprocess.CalledProcessError: If a Git operation fails.
    :raises OSError: If the checkout cannot be accessed.
    """
    manifest = repo / ".gitmodules"
    if manifest.is_symlink():
        raise ValueError("Expected a local .gitmodules file")
    if not manifest.exists():
        if branch or current or tag or (repo / "schema/submodules").is_dir():
            raise ValueError("Expected .gitmodules for the upstream product")
        return

    if not (branch or current):
        raise ValueError("Choose --upstream-branch, --use-current-upstream-branch, or --skip-upstream")

    entries = run_git(repo, "config", "--file", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$").splitlines()
    if len(entries) != 1:
        raise ValueError("Expected exactly one immediate upstream submodule")
    key, path = entries[0].split(" ", 1)
    branch_key = key.removesuffix(".path") + ".branch"
    selected = run_git(repo, "config", "--file", ".gitmodules", "--get", branch_key) if current else branch
    if not selected or selected.startswith("-"):
        raise ValueError("Invalid upstream branch")
    run_git(repo, "check-ref-format", f"refs/heads/{selected}")

    upstream = (repo / path).resolve()
    if not path or Path(path).is_absolute() or ".." in Path(path).parts or upstream != repo / path or upstream == repo:
        raise ValueError(f"Invalid submodule path: {path}")

    # The manifest is editable. Verify the path against the indexed gitlink
    # before allowing a checkout or fetch in a nested repository.
    entry = run_git(repo, "--literal-pathspecs", "ls-files", "--stage", "-z", "--", path)
    if not entry.startswith("160000 ") or entry.partition("\t")[2] != path + "\0":
        raise ValueError(f"Expected a registered Git submodule at {path}")

    # Git may leave an empty directory for an uninitialized submodule. Running
    # git there would otherwise operate on the parent product repository.
    if not (upstream / ".git").exists():
        if validate:
            raise ValueError(f"Initialize upstream submodule {path} before validation")
        run_git(repo, "--literal-pathspecs", "submodule", "update", "--init", "--", path)
    if (
        not (upstream / ".git").exists()
        or Path(run_git(upstream, "rev-parse", "--show-toplevel")).resolve() != upstream
    ):
        raise ValueError(f"Expected a Git checkout at {upstream}")

    validate_worktree(upstream, fail_on_dirty)
    ref = f"refs/remotes/origin/{selected}"
    if not validate:
        run_git(upstream, "fetch", "--tags", "origin", f"refs/heads/{selected}:{ref}")

    tags = run_git(upstream, "tag", "--merged", ref).splitlines()
    resolved = select_release_tag(tags, tag)
    print(f"Upstream {path}: {selected} at {resolved}")
    if validate:
        return

    # Use the full tag ref so a branch with the same name cannot win.
    run_git(upstream, "checkout", "--detach", f"refs/tags/{resolved}")
    if not current:
        run_git(repo, "config", "--file", ".gitmodules", branch_key, selected)
