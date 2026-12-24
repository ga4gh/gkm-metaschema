"""Prepare downloadable build templates for the documentation site."""

from pathlib import Path
from shutil import copyfile

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    """Copy both Makefiles and their shared pruning rules into the site assets.

    :raises OSError: If a template cannot be read or a download cannot be written.
    """
    templates = ROOT / "templates" / "product-schema"
    downloads = ROOT / "docs" / "assets" / "product-schema"
    downloads.mkdir(parents=True, exist_ok=True)

    # Give the two Makefiles distinct names in the same download directory.
    copyfile(templates / "Makefile", downloads / "Makefile")
    copyfile(templates / "schema" / "Makefile", downloads / "schema-Makefile")
    copyfile(templates / "prune.mk", downloads / "prune.mk")


if __name__ == "__main__":
    main()
