"""Tests for loading and applying product-level metaschema configuration."""

import json
import re
import warnings
from collections.abc import Callable
from pathlib import Path

import pytest

from ga4gh.gkm.metaschema.scripts.generate_split_schemas import write_split_schemas
from ga4gh.gkm.metaschema.tools.product_config import (
    SUPPRESS_UNSUPPORTED_KEY_WARNING_ENV,
    find_metaschema_config,
    load_metaschema_config,
)
from ga4gh.gkm.metaschema.tools.schema_processor import YamlSchemaProcessor


def test_metaschema_config_populates_imports_and_namespaces(
    schema_case_fixture: Callable[..., Path], schema_case_root: Path
) -> None:
    """Resolve an imported CURIE using the upstream product version."""
    source = schema_case_fixture("processor") / "example-source.yaml"

    p = YamlSchemaProcessor(source)

    assert p.id == "https://w3id.org/ga4gh/schema/example/1.0.0/example-source.yaml"
    assert "vrs" in p.imports
    assert p.imports["vrs"].imports == {}
    assert (
        find_metaschema_config(p.imports["vrs"].schema_fp) == schema_case_root / "processor/schema/vrs/metaschema.yaml"
    )
    assert p.namespaces["vrs"] == "/ga4gh/schema/vrs/2.2.0/json/"
    assert p.for_js["$defs"]["Example"]["properties"]["variation"]["$ref"] == "/ga4gh/schema/vrs/2.2.0/json/Variation"


def test_downstream_metaschema_only_needs_direct_imports(
    schema_case_fixture: Callable[..., Path],
) -> None:
    """Let each imported product load its own dependencies."""
    source = schema_case_fixture("direct-imports", "downstream") / "downstream-source.yaml"

    p = YamlSchemaProcessor(source)

    assert set(p.imports) == {"mid"}
    assert "upstream" not in p.namespaces
    assert set(p.imports["mid"].imports) == {"upstream"}
    assert p.imports["mid"].namespaces["upstream"] == "/ga4gh/schema/upstream/3.0.0/json/"
    assert (
        p.imports["mid"].for_js["$defs"]["MidClass"]["properties"]["upstream"]["$ref"]
        == "/ga4gh/schema/upstream/3.0.0/json/UpstreamClass"
    )


def test_nested_source_uses_top_level_metaschema_config(schema_case_root: Path) -> None:
    """Use the product config for nested sources."""
    source = schema_case_root / "schema-root/schema/va-spec/base/current-domain-entities-source.yaml"
    p = YamlSchemaProcessor(source)

    assert find_metaschema_config(p.schema_fp) == schema_case_root / "schema-root/schema/va-spec/metaschema.yaml"
    assert p.id == "https://w3id.org/ga4gh/schema/va-spec/1.1.0/base/current-domain-entities-source.yaml"


def test_nested_metaschema_config_raises_error(schema_case_root: Path) -> None:
    """Reject a second config below the product root."""
    source = schema_case_root / "nested-manifest/schema/example/nested/example-source.yaml"

    with pytest.raises(ValueError, match=re.escape("Nested metaschema.yaml files are not supported")):
        YamlSchemaProcessor(source)


def test_metaschema_config_uses_concrete_versions_in_js_outputs(
    schema_case_fixture: Callable[..., Path], tmp_path: Path
) -> None:
    """Write concrete versions in both processed and split JSON."""
    source = schema_case_fixture("processor") / "example-source.yaml"
    p = YamlSchemaProcessor(source)

    assert "{version}" not in json.dumps(p.for_js)
    assert "$refCurie" not in json.dumps(p.for_js)

    p.json_fp = tmp_path
    write_split_schemas(p)

    generated = (tmp_path / "Example").read_text()
    assert "/ga4gh/schema/vrs/2.2.0/json/Variation" in generated
    assert "{version}" not in generated
    assert "$refCurie" not in generated
    assert "https://w3id.org/ga4gh/schema/example/1.0.0/json/Example" in generated


def test_metaschema_config_rejects_version_template_in_source_id(
    schema_case_fixture: Callable[..., Path],
) -> None:
    """Require a concrete version in the source $id."""
    source = schema_case_fixture("stale-id") / "example-source.yaml"

    with pytest.raises(ValueError, match=r"example \$id version is \{version\}; expected 1.0.0"):
        YamlSchemaProcessor(source)


def test_metaschema_config_warns_about_unknown_keys(
    schema_case_fixture: Callable[..., Path],
) -> None:
    """Report unsupported keys and list the accepted sections."""
    source = schema_case_fixture("unknown-key") / "example-source.yaml"

    with pytest.warns(
        UserWarning,
        match="Ignoring unsupported metaschema config keys: unexpected. Allowed keys are: imports, namespaces, versions",
    ):
        YamlSchemaProcessor(source)


def test_metaschema_config_warns_once_for_unknown_keys(tmp_path: Path) -> None:
    """Warn once per config path and unknown key set."""
    config_fp = tmp_path / "metaschema.yaml"
    config_fp.write_text("versions:\n  example: 1.0.0\nunexpected: true\n", encoding="utf-8")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        load_metaschema_config(config_fp)
        load_metaschema_config(config_fp)

    matching_warnings = [
        warning
        for warning in caught
        if "Ignoring unsupported metaschema config keys: unexpected" in str(warning.message)
    ]
    assert len(matching_warnings) == 1


def test_metaschema_config_can_suppress_unknown_key_warning(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Suppress unsupported-key warnings for release-prep child commands."""
    config_fp = tmp_path / "metaschema.yaml"
    config_fp.write_text("versions:\n  example: 1.0.0\nunexpected: true\n", encoding="utf-8")
    monkeypatch.setenv(SUPPRESS_UNSUPPORTED_KEY_WARNING_ENV, "1")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        load_metaschema_config(config_fp)

    matching_warnings = [
        warning
        for warning in caught
        if "Ignoring unsupported metaschema config keys: unexpected" in str(warning.message)
    ]
    assert matching_warnings == []


def test_metaschema_config_ignores_source_imports_and_namespaces(
    schema_case_fixture: Callable[..., Path],
) -> None:
    """Give product settings precedence over source-local copies."""
    source = schema_case_fixture("source-local") / "example-source.yaml"
    imported = schema_case_fixture("source-local") / "config-vrs-source.yaml"

    with pytest.warns(UserWarning, match="ignoring source-local"):
        p = YamlSchemaProcessor(source)

    assert p.raw_schema["imports"]["vrs"] == str(imported)
    assert p.imports["vrs"].imports == {}
    assert p.namespaces["vrs"] == "/ga4gh/schema/vrs/2.2.0/json/"


def test_metaschema_config_allows_matching_concrete_namespace_version(
    schema_case_fixture: Callable[..., Path],
) -> None:
    """Accept a namespace pinned to the configured version."""
    source = schema_case_fixture("concrete-namespace") / "example-source.yaml"

    p = YamlSchemaProcessor(source)

    assert p.namespaces["vrs"] == "/ga4gh/schema/vrs/2.2.0/json/"


def test_metaschema_config_rejects_stale_concrete_namespace_version(
    schema_case_fixture: Callable[..., Path],
) -> None:
    """Report both versions when a pinned namespace is stale."""
    source = schema_case_fixture("stale-namespace") / "example-source.yaml"

    with pytest.raises(
        ValueError,
        match=re.escape("namespace vrs version is 2.0.0; expected 2.2.0"),
    ):
        YamlSchemaProcessor(source)


def test_metaschema_config_rejects_missing_namespace_version(
    schema_case_fixture: Callable[..., Path],
) -> None:
    """Reject a namespace template with no version to substitute."""
    source = schema_case_fixture("missing-namespace-version") / "example-source.yaml"

    with pytest.raises(
        ValueError,
        match=r"namespace vrs uses \{version\} but no version is configured for vrs",
    ):
        YamlSchemaProcessor(source)
