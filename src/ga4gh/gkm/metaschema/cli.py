"""Command-line interface for GKM schema generation and product releases."""

import argparse
from pathlib import Path

from ga4gh.gkm.metaschema.scripts import (
    convert_yaml_to_json,
    generate_classes,
    generate_merged_schema,
    generate_rst,
    generate_schema,
    generate_split_schemas,
)
from ga4gh.gkm.metaschema.tools.release_prep import prepare_release, update_schema_versions


def cli() -> None:
    """Parse a GKM subcommand and run it with its own options.

    :raises SystemExit: For help, argument errors, or a release command's exit status.
    :raises OSError: If schema files cannot be read or written.
    :raises ValueError: If the source schema fails validation.
    """
    parser = argparse.ArgumentParser(prog="gkm-msp", description=__doc__)
    commands = parser.add_subparsers(title="commands", dest="command", required=True, metavar="COMMAND")
    for name, module in (
        ("generate-schema", generate_schema),
        ("generate-merged-schema", generate_merged_schema),
        ("generate-split-schemas", generate_split_schemas),
        ("generate-classes", generate_classes),
        ("generate-rst", generate_rst),
    ):
        command = commands.add_parser(name, help=module.__doc__, description=module.__doc__)
        command.add_argument("source", type=Path, help="Source YAML file")
        command.set_defaults(generate=module.generate)

    commands.add_parser(
        "convert-yaml-to-json", help=convert_yaml_to_json.__doc__, description=convert_yaml_to_json.__doc__
    )
    for name, module in (("update-schema-versions", update_schema_versions), ("prepare-release", prepare_release)):
        command = commands.add_parser(name, help=module.__doc__, description=module.__doc__)
        module.add_arguments(command)
        command.set_defaults(release=module.cli)

    args = parser.parse_args()
    if args.command == "convert-yaml-to-json":
        convert_yaml_to_json.cli()
    elif hasattr(args, "generate"):
        args.generate(args.source)
    else:
        args.release(args)
