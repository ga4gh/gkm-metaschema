"""Prepare a local product release for review without committing or pushing."""

import argparse
import subprocess
import sys
from pathlib import Path

import semver
import yaml

from ga4gh.gkm.metaschema.tools.product_config import load_metaschema_config
from ga4gh.gkm.metaschema.tools.release_prep import update_schema_versions
from ga4gh.gkm.metaschema.tools.release_prep.file_operations import write_text_atomically
from ga4gh.gkm.metaschema.tools.release_prep.upstream_repositories import prepare_upstream_repository, validate_worktree


def _prepare_version_edit(config: Path, product: str, version: str) -> str:
    """Prepare a single version edit while preserving comments and formatting.

    :param config: Product configuration path.
    :param product: Version key owned by this repository.
    :param version: New semantic version without a leading v.
    :return: Updated YAML text.
    :raises ValueError: If the version or product key is invalid.
    :raises TypeError: If the config contains invalid mappings.
    :raises OSError: If the config cannot be read.
    :raises yaml.YAMLError: If the file contains invalid YAML.
    """
    if not semver.Version.is_valid(version):
        raise ValueError(f"Expected a semantic version without a leading v, got {version!r}")
    if config.is_symlink() or product not in load_metaschema_config(config).versions:
        raise ValueError(f"Expected a local versions.{product} entry in {config}")

    text = config.read_bytes().decode("utf-8")
    if any(isinstance(token, yaml.tokens.AliasToken) for token in yaml.scan(text, Loader=yaml.SafeLoader)):
        raise ValueError("Expand YAML aliases in the product configuration before release")
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    values = [
        value
        for key, section in root.value
        if key.value == "versions"
        for name, value in section.value
        if name.value == product
    ]
    if len(values) != 1:
        raise ValueError(f"Expected one version entry for {product}")
    node = values[0]
    start, end = node.start_mark.index, node.end_mark.index
    # An alias could point outside the versions section. Only edit a literal.
    quote = node.style or ""
    if quote not in {"", "'", '"'} or text[start:end] != f"{quote}{node.value}{quote}":
        raise ValueError(f"Use a literal version for {product}")
    return text[:start] + f"{quote}{version}{quote}" + text[end:]


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register command options for standalone and unified parsing.

    :param parser: Parser for this command.
    """
    parser.add_argument("--version", required=True, help="Product version without a leading v")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--upstream-branch", help="Track this upstream branch in .gitmodules")
    selection.add_argument("--use-current-upstream-branch", action="store_true", help="Keep the configured branch")
    selection.add_argument("--skip-upstream", action="store_true", help="Keep the current submodule checkout")
    parser.add_argument("--upstream-tag", help="Exact reachable tag instead of the highest semantic version")
    parser.add_argument("--validate", action="store_true", help="Check release inputs using local refs without edits")
    parser.add_argument("--fail-on-dirty", action="store_true", help="Reject uncommitted changes")


def main(argv: list[str] | None = None) -> int:
    """Resolve dependencies, update product versions, rebuild, and verify references.

    :param argv: Command arguments, defaulting to the command line.
    :return: Zero on success or one if the source checks fail.
    :raises ValueError: If release inputs or the working tree are invalid.
    :raises TypeError: If configuration sections have invalid types.
    :raises OSError: If files or commands are unavailable.
    :raises subprocess.CalledProcessError: If Git or Make fails.
    :raises yaml.YAMLError: If the product YAML cannot be parsed.
    """
    parser = argparse.ArgumentParser(prog="gkm-msp prepare-release", description=__doc__)
    add_arguments(parser)
    return run(parser.parse_args(argv))


def run(args: argparse.Namespace) -> int:
    """Resolve dependencies, update product versions, rebuild, and verify references.

    :param args: Parsed command options.
    :return: Zero on success or one if the source checks fail.
    :raises ValueError: If release inputs or the working tree are invalid.
    :raises TypeError: If configuration sections have invalid types.
    :raises OSError: If files or commands are unavailable.
    :raises subprocess.CalledProcessError: If Git or Make fails.
    :raises yaml.YAMLError: If the product YAML cannot be parsed.
    """
    if args.upstream_tag and not (args.upstream_branch or args.use_current_upstream_branch):
        raise ValueError("--upstream-tag requires an upstream branch selection")

    repo = Path.cwd().resolve()
    product = repo / "schema" / repo.name
    config = product / "metaschema.yaml"
    if not (repo / ".git").exists() or not config.is_file() or not (product.parent / "Makefile").is_file():
        raise ValueError(f"Run from the product repository root with schema/Makefile and {config}")
    # Downstream repositories may link to sibling dependencies. A release
    # must only edit the local product and run its own schema Makefile.
    if product.resolve() != product or (product.parent / "Makefile").is_symlink():
        raise ValueError("Expected a local product directory and schema Makefile")
    if not any(product.rglob("*-source.yaml")):
        raise ValueError(f"No source schemas under {product}")

    updated = _prepare_version_edit(config, repo.name, args.version)
    validate_worktree(repo, args.fail_on_dirty)
    if not args.skip_upstream:
        prepare_upstream_repository(
            repo,
            args.upstream_branch,
            args.use_current_upstream_branch,
            args.upstream_tag,
            args.validate,
            args.fail_on_dirty,
        )

    print(f"{repo.name} {args.version}: update {config}, run make clean and make all, then check references")
    if args.validate:
        return 0

    write_text_atomically(config, updated)
    source_args = ["--disallow-versioned-refs", str(product)]
    if update_schema_versions.main(source_args):
        return 1

    for target in ("clean", "all"):
        print(f"Running make {target} in {product.parent}", flush=True)
        subprocess.run(["make", target], cwd=product.parent, check=True)

    return update_schema_versions.main(["--check", *source_args])


def cli(args: argparse.Namespace) -> None:
    """Report release failures and leave the working tree available for review.

    :param args: Parsed command options.
    :raises SystemExit: With the release command's exit status.
    """
    try:
        result = run(args)
    except yaml.YAMLError:
        print("Invalid YAML. Check the product config and sources.", file=sys.stderr)
        result = 1
    except (OSError, ValueError, TypeError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        result = 1

    if result:
        print("Release preparation stopped. Review git status and git diff before retrying.", file=sys.stderr)
    raise SystemExit(result)
