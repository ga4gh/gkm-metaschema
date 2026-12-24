"""Exercise the installed GKM commands."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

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
    """Read standard input and write indented JSON."""
    document = "title: Example\n"
    result = subprocess.check_output([BIN / "gkm", "convert-yaml-to-json"], input=document, text=True)

    assert result == json.dumps({"title": "Example"}, indent=3)


def test_generate_schema() -> None:
    """Write processed YAML to standard output for a source-only build."""
    output = subprocess.check_output([BIN / "gkm", "generate-schema", SOURCE])

    assert "FoundationModel" in yaml.safe_load(output)["$defs"]


def test_generate_classes() -> None:
    """Write one exported class name per line for Makefile pruning."""
    output = subprocess.check_output([BIN / "gkm", "generate-classes", SOURCE], text=True)

    assert output == "FoundationModel\n"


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
