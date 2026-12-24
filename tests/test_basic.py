"""Check VRS processing, imports, and generated artifacts."""

import io
import json
import re
from pathlib import Path

import pytest
import yaml

from ga4gh.gkm.metaschema.scripts.source2classes import main as s2c
from ga4gh.gkm.metaschema.scripts.source2splitjs import split_defs_to_js
from ga4gh.gkm.metaschema.scripts.y2t import main as y2t
from ga4gh.gkm.metaschema.tools.source_proc import YamlSchemaProcessor

root = Path(__file__).parent


def test_mv_is_passthrough(vrs_processor):
    """Treat MolecularVariation as a passthrough class."""
    assert vrs_processor.class_is_passthrough("MolecularVariation")


def test_se_not_passthrough(vrs_processor):
    """Keep SequenceExpression as a distinct class."""
    assert not vrs_processor.class_is_passthrough("SequenceExpression")


def test_class_is_subclass(vrs_processor):
    """Recognize Allele as a Variation outside the Location hierarchy."""
    # Allele inherits directly from Variation. Location is an unrelated hierarchy.
    assert vrs_processor.class_is_subclass("Allele", "Variation")
    assert not vrs_processor.class_is_subclass("Allele", "Location")


def test_yaml_round_trip(vrs_processor):
    """Preserve the processed schema through YAML serialization."""
    # Round-trip in memory so the test never rewrites the VRS fixture.
    output = io.StringIO()

    vrs_processor.js_yaml_dump(output)

    assert yaml.safe_load(output.getvalue()) == vrs_processor.for_js


def test_merge_includes_imported_classes():
    """Include both local and imported classes in merged VRS output."""
    proc = YamlSchemaProcessor(root / "data/vrs/vrs-source.yaml")

    proc.merge_imported()

    assert {"Allele", "Coding"} <= proc.for_js["$defs"].keys()


def test_merged_create_diamond_import():
    """``recipes-source.yaml`` imports cat-vrs (which imports gkm-core + vrs)
    *and* gkm-core/vrs directly -- gkm-core is reached via two different
    routes (a diamond). ``merge_imported()`` must flatten this without
    raising, with no unresolved curie leaking and every $ref made local.
    """
    p = YamlSchemaProcessor(root / "data/catvrs/recipes-source.yaml")
    p.merge_imported()

    # gkm-core, reached via two different import paths, is merged exactly
    # once (a dict key can't duplicate; this just confirms it made it in).
    assert "Coding" in p.for_js["$defs"]
    # every class from the whole transitive closure is present
    for cls in ("CategoricalVariant", "DefiningAlleleConstraint", "Allele", "GeneFusion"):
        assert cls in p.for_js["$defs"]

    doc = json.dumps(p.for_js)
    assert "Curie" not in doc, "an unresolved *Curie key leaked into the merged document"
    for match in re.finditer(r'"\$ref":\s*"([^"]+)"', doc):
        assert match.group(1).startswith("#/"), f"non-local $ref survived the merge: {match.group(1)}"


def test_class_listing(vrs_processor, capsys):
    """List both concrete and abstract VRS classes."""
    s2c(vrs_processor)

    names = capsys.readouterr().out.splitlines()
    assert "Allele" in names
    assert "Variation" in names


def test_split_keeps_protected_definition_in_owner(tmp_path):
    """Keep a protected definition and its local reference in the owner file."""
    source = tmp_path / "example-source.yaml"
    source.write_text(
        """\
$schema: https://json-schema.org/draft/2020-12/schema
$id: https://example.org/schema/example/1.0.0/example-source.yaml
title: Example
type: object
$defs:
  Owner:
    maturity: draft
    type: object
    properties:
      detail:
        $ref: "#/$defs/Detail"
  Detail:
    maturity: draft
    protectedClassOf: Owner
    type: string
"""
    )
    proc = YamlSchemaProcessor(source)

    split_defs_to_js(proc)

    assert {path.name for path in proc.json_fp.iterdir()} == {"Owner"}
    owner = json.loads((proc.json_fp / "Owner").read_text())
    assert owner["$defs"]["Detail"]["type"] == "string"
    assert owner["properties"]["detail"]["$ref"] == "#/$defs/Detail"


def test_docs_create(tmp_path):
    """Compare generated Allele documentation with the VRS fixture."""
    proc = YamlSchemaProcessor(root / "data/vrs/vrs-source.yaml")
    expected = proc.def_fp / "Allele.rst"
    proc.def_fp = tmp_path

    y2t(proc)

    assert (tmp_path / "Allele.rst").read_bytes() == expected.read_bytes()


if __name__ == "__main__":
    pytest.main([__file__])
