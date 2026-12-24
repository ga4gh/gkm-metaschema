#!/usr/bin/env python3
"""Print the schema and its imported definitions as YAML."""

import sys
from pathlib import Path

from ga4gh.gkm.metaschema.tools.schema_processor import YamlSchemaProcessor


def generate(source_file: Path) -> None:
    """Print the schema and its imported definitions as YAML.

    :param source_file: Path to the source YAML.
    :raises OSError: If a file cannot be read or written.
    :raises ValueError: If schema validation fails.
    """
    processor = YamlSchemaProcessor(source_file)
    processor.merge_imported_schemas()
    processor.write_schema_yaml(sys.stdout)


def cli() -> None:
    """Run the legacy single-source command.

    :raises IndexError: If the source path is missing.
    :raises OSError: If reading or writing fails.
    :raises ValueError: If schema validation fails.
    """
    generate(Path(sys.argv[1]))


if __name__ == "__main__":
    cli()
