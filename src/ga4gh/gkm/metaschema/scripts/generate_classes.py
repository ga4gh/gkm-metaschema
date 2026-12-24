"""List exported class names."""

from pathlib import Path

from ga4gh.gkm.metaschema.tools.schema_processor import YamlSchemaProcessor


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
