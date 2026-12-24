"""Build the documented product examples outside the checkout."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates/product-schema"


def build(schema: Path, *targets: str) -> None:
    """Run the documented Make targets with the active environment's MSP scripts."""
    env = os.environ.copy()
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    subprocess.run(["make", *targets], cwd=schema, env=env, check=True)


@pytest.mark.parametrize("product", ["foundation", "dependent"])
def test_documented_product_output(tmp_path: Path, product: str) -> None:
    """Compare each published JSON example with the output of the downloadable templates."""
    schema = tmp_path / "schema"
    shutil.copytree(ROOT / "examples", schema)
    shutil.copy(TEMPLATES / "schema/Makefile", schema)
    for folder in schema.glob("*-product"):
        shutil.copy(TEMPLATES / "Makefile", folder)
        shutil.copy(TEMPLATES / "prune.mk", folder)

    build(schema, "clean", "all")

    guide = (ROOT / f"docs/example-workflow/{product}-product.md").read_text()
    example = re.search(r"```json\n(.*?)\n```", guide, re.DOTALL)
    assert example is not None

    output = schema / f"{product}-product"
    name = product.title() + "Model"
    assert json.loads((output / "json" / name).read_text()) == json.loads(example[1])
    assert (output / "def" / f"{name}.rst").is_file()


def test_profile_template_keeps_shared_docs(tmp_path: Path) -> None:
    """Prune stale profile files while keeping imported classes in the shared RST directory."""
    schema = tmp_path / "schema"
    shutil.copytree(ROOT / "examples/foundation-product", schema / "foundation-product")
    folder = schema / "dependent-product"
    shutil.copytree(ROOT / "examples/dependent-product", folder)
    shutil.copy(TEMPLATES / "Makefile", folder)
    shutil.copy(TEMPLATES / "prune.mk", folder)

    # The profile name must agree in the filename and the final ID segment.
    original = folder / "dependent-source.yaml"
    profile = folder / "trial-profile-source.yaml"
    profile.write_text(original.read_text().replace("/dependent-source.yaml", "/trial-profile-source.yaml"))
    original.unlink()
    stale = folder / "def/trial/Retired.rst"
    stale.parent.mkdir(parents=True)
    stale.touch()

    build(folder, "all")

    assert not stale.exists()
    assert (folder / "json/trial/DependentModel").is_file()
    assert (folder / "def/trial/DependentModel.rst").is_file()
    assert (folder / "def/FoundationModel.rst").is_file()
