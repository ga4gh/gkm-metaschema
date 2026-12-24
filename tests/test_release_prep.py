"""Exercise local release preparation with real Git checkouts and Make targets."""

import subprocess
import sys
from pathlib import Path

import pytest

from ga4gh.gkm.metaschema.tools.release_prep.prepare_release import main
from ga4gh.gkm.metaschema.tools.release_prep.upstream_repositories import select_release_tag


def git(repo: Path, *args: str) -> str:
    """Run Git against a temporary repository with a local test identity."""
    return subprocess.check_output(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        text=True,
    ).strip()


@pytest.fixture
def product(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a committed product with a build that records the updated source."""
    repo = tmp_path / "example"
    schema = repo / "schema/example"
    schema.mkdir(parents=True)
    (schema / "metaschema.yaml").write_text("versions:\n  example: '1.0.0'  # local version\n")
    (schema / "example-source.yaml").write_text("$id: /ga4gh/schema/example/1.0.0/example-source.yaml\n")
    (repo / "schema/Makefile").write_text(
        "clean:\n\techo clean > steps\nall:\n\tcat example/example-source.yaml >> steps\n"
    )
    git(repo, "init", "-b", "main")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "Initial product")
    monkeypatch.chdir(repo)
    return repo


def test_validate_release_command(product: Path) -> None:
    """Validate a release through the installed command without editing the checkout."""
    command = Path(sys.executable).parent / "gkm-msp"
    subprocess.run([command, "prepare-release", "--version", "1.1.0", "--validate", "--fail-on-dirty"], check=True)

    assert not git(product, "status", "--porcelain")


def test_prepare_local_release(product: Path) -> None:
    """Rebuild from the new version while retaining config comments and an empty index."""
    before = git(product, "rev-parse", "HEAD")

    assert main(["--version", "1.1.0", "--fail-on-dirty"]) == 0

    config = product / "schema/example/metaschema.yaml"
    assert config.read_text() == "versions:\n  example: '1.1.0'  # local version\n"
    assert (product / "schema/steps").read_text() == "clean\n$id: /ga4gh/schema/example/1.1.0/example-source.yaml\n"
    assert git(product, "rev-parse", "HEAD") == before
    assert not git(product, "diff", "--cached", "--name-only")


def test_dirty_release_stops_before_edits(product: Path) -> None:
    """Leave the checkout untouched when a clean working tree is required."""
    (product / "notes").write_text("work in progress")

    with pytest.raises(ValueError, match="Uncommitted changes"):
        main(["--version", "1.1.0", "--fail-on-dirty"])

    assert git(product, "status", "--porcelain") == "?? notes"


def test_release_checks_after_build(product: Path) -> None:
    """Detect a build step that reintroduces a stale version."""
    (product / "schema/Makefile").write_text(
        "clean:\n\ttrue\nall:\n\techo '$$id: /ga4gh/schema/example/1.0.0/old' > example/example-source.yaml\n"
    )

    assert main(["--version", "1.1.0"]) == 1


def test_tag_precedence() -> None:
    """Compare semantic versions numerically and prefer final releases over prereleases."""
    tags = ["v1.9.0", "1.10.0", "v1.10.0-ballot.2026-07.1", "unrelated"]

    assert select_release_tag(tags, None) == "1.10.0"
    assert select_release_tag(tags, "v1.9.0") == "v1.9.0"


@pytest.fixture
def downstream(product: Path, tmp_path: Path) -> Path:
    """Add a submodule with one tagged commit and one newer untagged commit."""
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    git(upstream, "init", "-b", "main")
    git(upstream, "commit", "--allow-empty", "-m", "Release")
    git(upstream, "-c", "tag.gpgSign=false", "tag", "v2.0.0")
    git(upstream, "commit", "--allow-empty", "-m", "Unreleased changes")

    path = "schema/submodules/upstream"
    git(product, "-c", "protocol.file.allow=always", "submodule", "add", "-b", "main", str(upstream), path)
    git(product, "commit", "-m", "Add upstream")
    return product / path


def test_validate_then_check_out_release(downstream: Path) -> None:
    """Validate locally, then detach at the release tag instead of the branch tip."""
    args = ["--version", "1.1.0", "--use-current-upstream-branch"]
    original = git(downstream, "rev-parse", "HEAD")

    assert main([*args, "--validate"]) == 0
    assert git(downstream, "rev-parse", "HEAD") == original
    assert not git(Path.cwd(), "status", "--porcelain")

    assert main(args) == 0
    assert git(downstream, "rev-parse", "HEAD") == git(downstream, "rev-parse", "v2.0.0")
    assert git(downstream, "rev-parse", "HEAD") != original


def test_missing_tag_preserves_product(downstream: Path) -> None:
    """Resolve an explicit tag before editing the product or its submodule metadata."""
    with pytest.raises(ValueError, match="not reachable"):
        main(["--version", "1.1.0", "--upstream-branch", "main", "--upstream-tag", "v9.9.9"])

    assert not git(Path.cwd(), "status", "--porcelain")


def test_release_requires_registered_submodule(product: Path) -> None:
    """Reject a manifest that points to an unrelated checkout inside the product."""
    (product / ".gitmodules").write_text('[submodule "unrelated"]\n path = other\n branch = main\n')
    other = product / "other"
    other.mkdir()
    git(other, "init", "-b", "main")

    with pytest.raises(ValueError, match="registered Git submodule"):
        main(["--version", "1.1.0", "--use-current-upstream-branch"])

    assert not git(product, "diff", "--name-only")


def test_release_rejects_linked_build_script(product: Path) -> None:
    """Do not run a Makefile redirected outside the schema checkout."""
    makefile = product / "schema/Makefile"
    makefile.rename(product / "other.mk")
    makefile.symlink_to(product / "other.mk")

    with pytest.raises(ValueError, match="local product"):
        main(["--version", "1.1.0"])

    assert not (product / "schema/steps").exists()
