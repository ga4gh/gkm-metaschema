"""Combine inherited property constraints and check iriReference alternatives."""

import copy


def ref_or_curie_target(node: object) -> str | None:
    """Bare class name a ``$ref``/``$refCurie`` value points at, or None."""
    if not isinstance(node, dict):
        return None
    ref = node.get("$ref") or node.get("$refCurie")
    if not ref:
        return None
    frag = ref.split("#")[-1]  # drop any JSON-pointer fragment
    name = frag.rsplit("/", 1)[-1]  # last path segment
    return name.rsplit(":", 1)[-1] or None  # strip a CURIE namespace prefix


def schema_offers_irireference(node: object) -> bool:
    """Recursively check whether a property schema fragment includes
    ``iriReference`` as an alternative anywhere within it -- a
    ``$ref``/``$refCurie`` that resolves to a class literally named
    ``iriReference``, at any nesting depth (e.g. inside a ``oneOf``/``anyOf``,
    or under ``items`` for an array property)."""
    if isinstance(node, dict):
        if ref_or_curie_target(node) == "iriReference":
            return True
        return any(schema_offers_irireference(v) for v in node.values())
    if isinstance(node, list):
        return any(schema_offers_irireference(item) for item in node)
    return False


def merge_inherited_property(merged: dict, override: dict) -> None:
    """Specialize an inherited property schema in place with a subclass's
    override, the way ``inherits:`` does: a ``$ref``/``$refCurie`` replaces
    the inherited ``oneOf``/``anyOf`` (and vice versa), then the override's
    keys win. Annotation-only keys (description, $comment, ...) leave the
    inherited constraints in place."""
    # Pop only the keys the override does not itself set, so an inherited
    # $ref the override replaces keeps its position in the emitted schema.
    if "$ref" in override or "$refCurie" in override:
        merged.pop("oneOf", None)
        merged.pop("anyOf", None)
    if "$ref" in override:
        merged.pop("$refCurie", None)
    if "$refCurie" in override:
        merged.pop("$ref", None)
    if "oneOf" in override or "anyOf" in override:
        merged.pop("$ref", None)
        merged.pop("$refCurie", None)
    merged.update(override)


def compose_property(base: dict | bool, override: dict | bool) -> dict | bool:
    """Effective schema of a property an ``allOf`` member's local override
    further constrains, for the LostIriReferenceWarning check only. Like
    ``inherits:`` specialization, except ``items`` composes recursively (an
    ``allOf`` override of ``items`` intersects with, rather than replaces,
    the base's item schema), and boolean schemas compose as JSON Schema
    does: ``false`` absorbs, ``true`` adds nothing."""
    if base is False or override is False:
        return False
    if not isinstance(override, dict):
        return base
    if not isinstance(base, dict):
        return override
    composed = copy.deepcopy(base)
    merge_inherited_property(composed, {k: v for k, v in override.items() if k != "items"})
    if "items" in override:
        composed["items"] = compose_property(base.get("items", True), override["items"])
    return composed
