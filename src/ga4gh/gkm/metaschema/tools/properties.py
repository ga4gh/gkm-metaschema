"""Combine inherited property constraints and check iriReference alternatives."""

import copy


def ref_or_curie_target(node: object) -> str | None:
    """Extract the class name from a reference or CURIE.

    :param node: Schema fragment to inspect for a reference.
    :return: The unqualified class name, or None if absent.
    """
    if not isinstance(node, dict):
        return None
    ref = node.get("$ref") or node.get("$refCurie")
    if not ref:
        return None

    frag = ref.split("#")[-1]  # drop any JSON-pointer fragment
    name = frag.rsplit("/", 1)[-1]  # last path segment
    return name.rsplit(":", 1)[-1] or None  # strip a CURIE namespace prefix


def schema_offers_irireference(node: object) -> bool:
    """Search nested alternatives and array items for iriReference.

    :param node: Property schema to inspect.
    :return: Whether any reference targets iriReference.
    """
    if isinstance(node, dict):
        if ref_or_curie_target(node) == "iriReference":
            return True
        return any(schema_offers_irireference(v) for v in node.values())
    if isinstance(node, list):
        return any(schema_offers_irireference(item) for item in node)
    return False


def merge_inherited_property(merged: dict, override: dict) -> None:
    """Apply a subclass override in place, preserving inherited key order.

    A reference replaces inherited alternatives and vice versa. Annotation
    changes alone leave the inherited constraints intact.

    :param merged: Inherited property schema to update.
    :param override: Property fields supplied by the subclass.
    """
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
    """Combine property constraints for the lost iriReference check.

    Compose array items recursively. A false schema rules out all values.

    :param base: Constraint from an earlier allOf member.
    :param override: Additional constraint on the same property.
    :return: The effective schema used to check for lost alternatives.
    """
    # In allOf, false forbids every value and true adds no constraint.
    # The same rule applies to array items at any nesting depth.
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
