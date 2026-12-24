#!/usr/bin/env python3
"""List exported class names."""

import argparse
from pathlib import Path

from ga4gh.gkm.metaschema.tools.schema_processor import YamlSchemaProcessor

parser = argparse.ArgumentParser()
parser.add_argument("infile")


def main(proc):
    """Print one name per exported class.

    :param proc: Processed source schema.
    """
    for cls in proc.processed_classes:
        if proc.is_protected_class(cls):
            continue
        print(cls)


def generate(source_file: Path) -> None:
    """List exported class names.

    :param source_file: Path to the source YAML.
    :raises OSError: If a file cannot be read or written.
    :raises ValueError: If schema validation fails.
    """
    processor = YamlSchemaProcessor(source_file)
    main(processor)


def cli() -> None:
    """Run the legacy single-source command.

    :raises SystemExit: For help or invalid arguments.
    """
    generate(Path(parser.parse_args().infile))


if __name__ == "__main__":
    cli()
