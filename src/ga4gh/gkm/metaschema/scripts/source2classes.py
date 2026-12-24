"""Compatibility imports for generate_classes."""

from ga4gh.gkm.metaschema.scripts.generate_classes import (
    cli,
    main,
    parser,
)

__all__ = ["parser", "cli", "main"]

if __name__ == "__main__":
    cli()
