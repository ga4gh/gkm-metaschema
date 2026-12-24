"""Metaschema config helpers for source schema processing."""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import TYPE_CHECKING

from ga4gh.gkm.metaschema.tools.product_config import (
    ALLOWED_CONFIG_KEYS,
    METASCHEMA_FN,
    find_metaschema_config,
    find_stale_schema_url_versions,
    load_imported_versions,
    load_metaschema_config,
    render_namespaces,
)

if TYPE_CHECKING:
    from ga4gh.gkm.metaschema.tools.schema_processor import YamlSchemaProcessor


def apply_metaschema_config(processor: YamlSchemaProcessor) -> None:
    """Apply owning ``metaschema.yaml`` settings to a source schema.

    Example:
        A source schema that uses ``$refCurie: vrs:Allele`` receives the
        configured ``vrs`` import and rendered ``vrs`` namespace from the owning
        ``metaschema.yaml``. Source-local ``imports``, ``namespaces``, and
        ``versions`` are removed because the metaschema config is authoritative.

    :param processor: Processor whose raw schema is updated before imports are loaded.
    :raises ValueError: If config placement, namespace versions, or the source ID is invalid.
    :raises TypeError: If a managed section is not a string mapping.
    """
    config_fp = find_metaschema_config(processor.schema_fp)
    if config_fp is None:
        return

    metaschema_config = load_metaschema_config(config_fp)
    config_versions = load_imported_versions(config_fp, metaschema_config.imports) | metaschema_config.versions
    if "$id" in processor.raw_schema:
        validate_schema_id_versions(processor, config_versions)

    _remove_local_source_config(processor, config_fp)
    # Sibling sources share a config. Loading every listed import would make
    # otherwise independent sources import each other.
    used_aliases = _find_referenced_import_aliases(processor)
    imports = _resolve_referenced_imports(processor, config_fp, metaschema_config.imports, used_aliases)
    if imports:
        processor.raw_schema["imports"] = imports

    try:
        namespaces = render_namespaces(metaschema_config.namespaces, config_versions)
    except ValueError as error:
        raise ValueError(f"{config_fp}: {error}") from error

    if namespaces:
        processor.raw_schema["namespaces"] = {key: value for key, value in namespaces.items() if key in used_aliases}


def validate_schema_id_versions(processor: YamlSchemaProcessor, versions: dict[str, str]) -> None:
    """Validate that the source ``$id`` uses configured concrete versions.

    :param processor: Owning schema processor.
    :param versions: Version strings keyed by spec name.
    :raises ValueError: If the source ``$id`` has a stale or templated version.
    """
    stale_versions = find_stale_schema_url_versions(processor.raw_schema["$id"], versions)
    if not stale_versions:
        return

    products = ", ".join(item.spec for item in stale_versions)
    actual_versions = ", ".join(item.actual_version for item in stale_versions)
    expected_versions = ", ".join(item.expected_version for item in stale_versions)
    msg = f"{processor.schema_fp}: {products} $id version is {actual_versions}; expected {expected_versions}"
    raise ValueError(msg)


def _remove_local_source_config(processor: YamlSchemaProcessor, config_fp: Path) -> None:
    """Remove config keys that must be defined only in ``metaschema.yaml``.

    :param processor: Owning schema processor.
    :param config_fp: Owning metaschema config path.
    """
    disallowed_keys = ALLOWED_CONFIG_KEYS & set(processor.raw_schema)
    if not disallowed_keys:
        return

    keys = ", ".join(sorted(disallowed_keys))
    msg = (
        f"{processor.schema_fp} is managed by {config_fp}, so ignoring source-local "
        f"{keys}. Define these values only in {METASCHEMA_FN}."
    )
    warnings.warn(msg, stacklevel=2)

    for key in disallowed_keys:
        processor.raw_schema.pop(key, None)


def _resolve_referenced_imports(
    processor: YamlSchemaProcessor,
    config_fp: Path,
    config_imports: dict[str, str],
    used_aliases: set[str],
) -> dict[str, str]:
    """Return configured imports used by the current source schema.

    :param processor: Owning schema processor.
    :param config_fp: Owning metaschema config path.
    :param config_imports: Import aliases and source paths from config.
    :param used_aliases: Namespace aliases referenced by this source.
    :return: Import aliases and absolute source paths for the schema.
    """
    resolved_imports: dict[str, str] = {}
    for alias, import_value in config_imports.items():
        if alias not in used_aliases:
            continue

        import_fp = Path(import_value)
        if not import_fp.is_absolute():
            import_fp = config_fp.parent / import_fp

        if import_fp.resolve() == processor.schema_fp.resolve():
            continue

        resolved_imports[alias] = str(import_fp)
    return resolved_imports


def _find_referenced_import_aliases(processor: YamlSchemaProcessor) -> set[str]:
    """Return namespace aliases referenced by the source schema.

    :param processor: Owning schema processor.
    :return: Aliases used in CURIEs and inheritance.
    """
    used_aliases: set[str] = set()

    def collect(node: object) -> None:
        """Collect referenced aliases from one schema node.

        :param node: Schema node to inspect.
        """
        if isinstance(node, dict):
            for key, value in node.items():
                if key in {"$refCurie", "inherits"} and isinstance(value, str) and ":" in value:
                    used_aliases.add(value.split(":", 1)[0])
                collect(value)
            return

        if isinstance(node, list):
            for item in node:
                collect(item)

    collect(processor.raw_schema)
    return used_aliases
