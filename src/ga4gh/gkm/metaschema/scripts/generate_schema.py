"""Print the processed schema as YAML."""

import sys
from pathlib import Path

from ga4gh.gkm.metaschema.tools.schema_processor import YamlSchemaProcessor


def generate(source_file: Path) -> None:
    """Print the processed schema as YAML.

    :param source_file: Path to the source YAML.
    :raises OSError: If a file cannot be read or written.
    :raises ValueError: If schema validation fails.
    """
    processor = YamlSchemaProcessor(source_file)
    processor.write_schema_yaml(sys.stdout)
