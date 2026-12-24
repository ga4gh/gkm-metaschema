"""Compatibility imports for generate_rst."""

from ga4gh.gkm.metaschema.scripts.generate_rst import (
    MATURITY_MAPPING,
    ORDERED_MAPPING,
    add_ga4gh_digest,
    build_cross_references,
    cli,
    describe_composition_member,
    env,
    get_ancestor_with_attributes,
    main,
    render_additional_constraints,
    render_class,
    render_information_model,
    resolve_cardinality,
    resolve_composition,
    resolve_flags,
    resolve_type,
    templates_dir,
)
from ga4gh.gkm.metaschema.scripts.generate_rst import flatten_all_of as flatten_allof

__all__ = [
    "MATURITY_MAPPING",
    "ORDERED_MAPPING",
    "env",
    "templates_dir",
    "add_ga4gh_digest",
    "build_cross_references",
    "cli",
    "describe_composition_member",
    "flatten_allof",
    "get_ancestor_with_attributes",
    "main",
    "render_additional_constraints",
    "render_class",
    "render_information_model",
    "resolve_cardinality",
    "resolve_composition",
    "resolve_flags",
    "resolve_type",
]

if __name__ == "__main__":
    cli()
