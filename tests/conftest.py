"""Shared pytest fixtures for the metaschema test suite.

The YamlSchemaProcessor is expensive to build (it parses YAML and resolves
imports), and it is immutable once constructed, so the processors are built
once per session and reused across tests.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from ga4gh.gkm.metaschema.tools.schema_processor import YamlSchemaProcessor

DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="session")
def gkm_core_processor() -> YamlSchemaProcessor:
    return YamlSchemaProcessor(DATA / "gkm-core/gkm-core-source.yaml")


@pytest.fixture(scope="session")
def vrs_processor() -> YamlSchemaProcessor:
    return YamlSchemaProcessor(DATA / "vrs/vrs-source.yaml")


@pytest.fixture(scope="session")
def cat_vrs_processor() -> YamlSchemaProcessor:
    return YamlSchemaProcessor(DATA / "catvrs/cat-vrs-source.yaml")


@pytest.fixture(scope="session")
def recipes_processor() -> YamlSchemaProcessor:
    return YamlSchemaProcessor(DATA / "catvrs/recipes-source.yaml")


@pytest.fixture(scope="session")
def schema_case_root() -> Path:
    """Locate product trees used by config and version tests."""
    return DATA / "config"


@pytest.fixture(scope="session")
def schema_case_fixture(schema_case_root: Path) -> Callable[..., Path]:
    """Locate a product in a named configuration scenario."""

    def product_path(case: str, product: str = "example") -> Path:
        """Return the product directory under the scenario's schema root."""
        return schema_case_root / case / "schema" / product

    return product_path
