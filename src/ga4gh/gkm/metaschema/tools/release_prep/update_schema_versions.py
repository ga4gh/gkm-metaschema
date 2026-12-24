"""Check or update configured version segments in source YAML without reformatting it."""

import argparse
import sys
from collections.abc import Iterator
from pathlib import Path

import yaml

from ga4gh.gkm.metaschema.tools.product_config import (
    ALLOWED_CONFIG_KEYS,
    SCHEMA_URL_RE,
    find_metaschema_config,
    load_imported_versions,
    load_metaschema_config,
)
from ga4gh.gkm.metaschema.tools.release_prep.file_operations import write_text_atomically


def _iter_schema_references(node: yaml.Node, seen: set[int]) -> Iterator[tuple[str, yaml.ScalarNode]]:
    """Yield schema ID and reference values once, including values inside arrays.

    :param node: YAML subtree to inspect.
    :param seen: Node identities already visited through anchors or aliases.
    :yield: Field name and scalar with its original source offsets.
    """
    if id(node) in seen:
        return
    seen.add(id(node))

    if isinstance(node, yaml.SequenceNode):
        for item in node.value:
            yield from _iter_schema_references(item, seen)
    elif isinstance(node, yaml.MappingNode):
        for key, value in node.value:
            if key.value in ("$id", "$ref") and isinstance(value, yaml.ScalarNode):
                yield key.value, value
            else:
                yield from _iter_schema_references(value, seen)


def _plan_version_updates(file: Path, check: bool, strict: bool) -> tuple[str | None, bool]:
    """Collect version edits and report policy violations for one source.

    :param file: Source YAML path.
    :param check: Treat stale versions as errors.
    :param strict: Reject hard-coded references to managed products.
    :return: Updated text if it differs, and whether any errors were found.
    :raises ValueError: If the source or product configuration is invalid.
    :raises TypeError: If configuration sections have invalid types.
    :raises OSError: If an input cannot be read.
    :raises yaml.YAMLError: If an input contains invalid YAML.
    """
    config_path = find_metaschema_config(file)
    if config_path is None:
        raise ValueError(f"No metaschema.yaml config found for {file}")

    config = load_metaschema_config(config_path)
    versions = load_imported_versions(config_path, config.imports) | config.versions
    text = file.read_bytes().decode("utf-8")
    # Aliases share their anchor's source offsets. Editing an aliased $ref
    # could also change a description or example outside the managed fields.
    if any(isinstance(token, yaml.tokens.AliasToken) for token in yaml.scan(text, Loader=yaml.SafeLoader)):
        raise ValueError(f"{file}: expand YAML aliases before checking or updating versions")
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    if not isinstance(root, yaml.MappingNode):
        raise ValueError(f"{file}: expected a schema mapping")

    failed = False
    for key, _ in root.value:
        if key.value in ALLOWED_CONFIG_KEYS:
            # Local settings may contain hand-written paths. Leave migration to
            # the author instead of deleting a block and its associated comments.
            print(f"{file}:{key.start_mark.line + 1}: {key.value} is managed by metaschema.yaml", file=sys.stderr)
            failed = True

    edits = {}
    for field, node in _iter_schema_references(root, set()):
        match = SCHEMA_URL_RE.match(node.value)
        if not match or match["spec"] not in versions:
            continue

        product = match["spec"]
        expected = versions[product]
        location = f"{file}:{node.start_mark.line + 1}"
        if strict and field == "$ref":
            print(f"{location}: hard-coded $ref to {product}. Use $refCurie.", file=sys.stderr)
            failed = True
            continue

        if match["version"] == expected:
            continue

        print(f"{location}: {product} is {match['version']}; expected {expected}", file=sys.stderr)
        if check:
            failed = True
            continue

        # Edit the original token, preserving quote style, comments and CRLF.
        # Escaped and folded strings can have different decoded offsets.
        raw = text[node.start_mark.index : node.end_mark.index]
        offset = raw.find(node.value)
        if offset < 0:
            raise ValueError(f"{location}: cannot safely edit an escaped or folded URL")
        start = node.start_mark.index + offset
        edits[start + match.start("version"), start + match.end("version")] = expected

    if not edits:
        return None, failed

    # Later replacements must not shift the offsets of earlier fields.
    for (start, end), version in sorted(edits.items(), reverse=True):
        text = text[:start] + version + text[end:]
    yaml.safe_load(text)
    return text, failed


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register command options for standalone and unified parsing.

    :param parser: Parser for this command.
    """
    parser.add_argument("paths", nargs="+", type=Path, help="Source YAML file or directory to scan recursively")
    parser.add_argument("--check", action="store_true", help="Report stale versions without writing files")
    parser.add_argument("--disallow-versioned-refs", action="store_true", help="Require CURIEs for managed imports")


def main(argv: list[str] | None = None) -> int:
    """Check all inputs before replacing any changed files.

    :param argv: File or directory arguments and options, defaulting to the command line.
    :return: Zero on success or one for stale versions in check mode or policy violations.
    :raises ValueError: If a source or configuration is missing or invalid.
    :raises TypeError: If a configuration section has the wrong type.
    :raises OSError: If a file cannot be read or replaced.
    :raises yaml.YAMLError: If an input contains invalid YAML.
    """
    parser = argparse.ArgumentParser(prog="gkm-msp update-schema-versions", description=__doc__)
    add_arguments(parser)
    return run(parser.parse_args(argv))


def run(args: argparse.Namespace) -> int:
    """Check all inputs before replacing any changed files.

    :param args: Parsed command options.
    :return: Zero on success or one for stale versions in check mode or policy violations.
    :raises ValueError: If a source or configuration is missing or invalid.
    :raises TypeError: If a configuration section has the wrong type.
    :raises OSError: If a file cannot be read or replaced.
    :raises yaml.YAMLError: If an input contains invalid YAML.
    """
    files = set()
    for path in args.paths:
        if path.is_symlink():
            raise ValueError(f"Refusing to follow a symbolic link: {path}")
        if not path.is_dir() and (
            not path.is_file() or path.suffix not in {".yaml", ".yml"} or path.name == "metaschema.yaml"
        ):
            raise ValueError(f"Expected a source YAML file or directory: {path}")
        files.update(path.rglob("*-source.yaml") if path.is_dir() else [path])
    if not files:
        raise ValueError("No *-source.yaml files found")

    updates = {}
    failed = False
    for file in sorted(files):
        if file.is_symlink() or not file.is_file():
            raise ValueError(f"Expected a regular source file: {file}")
        text, errors = _plan_version_updates(file, args.check, args.disallow_versioned_refs)
        failed |= errors
        if text is not None:
            updates[file] = text

    if failed:
        return 1

    for file, text in updates.items():
        write_text_atomically(file, text)
    return 0


def cli(args: argparse.Namespace) -> None:
    """Run gkm-msp update-schema-versions and report input errors without a traceback.

    :param args: Parsed command options.
    :raises SystemExit: With the command status or a diagnostic message.
    """
    try:
        raise SystemExit(run(args))
    except yaml.YAMLError as error:
        raise SystemExit("Invalid YAML. Check the source and product config.") from error
    except (OSError, ValueError, TypeError) as error:
        raise SystemExit(str(error)) from error
