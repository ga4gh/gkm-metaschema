"""Compatibility imports for schema_processor."""

from ga4gh.gkm.metaschema.tools.schema_processor import (
    SCHEMA_DEF_KEYWORD_BY_VERSION,
    LostIriReferenceWarning,
    YamlSchemaProcessor,
    curie_re,
    defs_re,
    link_re,
    maturity_levels,
    ref_re,
)

__all__ = [
    "LostIriReferenceWarning",
    "SCHEMA_DEF_KEYWORD_BY_VERSION",
    "YamlSchemaProcessor",
    "curie_re",
    "defs_re",
    "link_re",
    "maturity_levels",
    "ref_re",
]
