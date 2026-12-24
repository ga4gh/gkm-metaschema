"""Compatibility imports for generate_split_schemas."""

from ga4gh.gkm.metaschema.scripts.generate_split_schemas import cli, parser
from ga4gh.gkm.metaschema.scripts.generate_split_schemas import write_split_schemas as split_defs_to_js

__all__ = ["parser", "cli", "split_defs_to_js"]

if __name__ == "__main__":
    cli()
