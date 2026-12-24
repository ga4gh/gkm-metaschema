"""Exercise the installed GKM commands and compatibility entry points."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from ga4gh.gkm.metaschema.tools.source_proc import YamlSchemaProcessor

BIN = Path(sys.executable).parent
EXAMPLES = Path(__file__).parents[1] / "examples"
SOURCE = EXAMPLES / "foundation-product/foundation-source.yaml"


def test_command_help() -> None:
    """List generation and release commands without requiring a product checkout."""
    help_text = subprocess.check_output([BIN / "gkm", "--help"], text=True)

    assert "generate-merged-schema" in help_text
    assert "prepare-release" in help_text
    assert "update-schema-versions" in help_text


def test_convert_yaml() -> None:
    """Read standard input and preserve the legacy converter's JSON formatting."""
    document = "title: Example\n"
    result = subprocess.check_output([BIN / "gkm", "convert-yaml-to-json"], input=document, text=True)

    assert json.loads(result) == {"title": "Example"}
    assert result == subprocess.check_output([BIN / "jsy2js"], input=document, text=True)


@pytest.mark.parametrize(
    ("command", "legacy"),
    [
        ("generate-schema", "source2jsy"),
        ("generate-merged-schema", "source2mergedjsy"),
        ("generate-classes", "source2classes"),
    ],
)
def test_stdout_matches_legacy_command(command: str, legacy: str) -> None:
    """Keep stdout compatible with product Makefiles that redirect it to a file."""
    output = subprocess.check_output([BIN / "gkm", command, SOURCE])

    assert output
    assert output == subprocess.check_output([BIN / legacy, SOURCE])


def test_merged_schema_includes_imports(tmp_path: Path) -> None:
    """Include the foundation class when merging a dependent product."""
    schema = shutil.copytree(EXAMPLES, tmp_path / "schema")
    source = schema / "dependent-product/dependent-source.yaml"

    output = subprocess.check_output([BIN / "gkm", "generate-merged-schema", source])

    assert {"DependentModel", "FoundationModel"} <= yaml.safe_load(output)["$defs"].keys()


def test_check_stale_source(tmp_path: Path) -> None:
    """Signal stale versions through the exit status without rewriting the source."""
    product = shutil.copytree(SOURCE.parent, tmp_path / "schema/foundation-product")
    source = product / SOURCE.name
    stale = source.read_text().replace("1.0.0", "0.1.0")
    source.write_text(stale)

    command = [BIN / "gkm", "update-schema-versions"]
    result = subprocess.run([*command, "--check", source], check=False)

    assert result.returncode == 1
    assert source.read_text() == stale

    subprocess.run([*command, source], check=True)
    assert source.read_text() == SOURCE.read_text()


def test_legacy_processor_api() -> None:
    """Allow existing callers to load and query a class through the original import."""
    processor = YamlSchemaProcessor(SOURCE)

    assert not processor.class_is_abstract("FoundationModel")
    assert processor.get_class_abs_path("FoundationModel", "json").endswith("/json/FoundationModel")
