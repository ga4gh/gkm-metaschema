"""Compatibility imports for generate_schema."""

from ga4gh.gkm.metaschema.scripts.generate_schema import (
    cli,
)

__all__ = ["cli"]

if __name__ == "__main__":
    cli()
