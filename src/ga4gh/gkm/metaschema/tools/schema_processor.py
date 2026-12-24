#!/usr/bin/env python3
"""Resolve schema imports, inheritance, and references for artifact generation."""

import copy
import json
import re
import warnings
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

import yaml

from ga4gh.gkm.metaschema.tools.schema_config import apply_metaschema_config
from ga4gh.gkm.metaschema.tools.schema_properties import (
    compose_property,
    merge_inherited_property,
    ref_or_curie_target,
    supports_iri_reference,
)

SCHEMA_DEF_KEYWORD_BY_VERSION = {
    "https://json-schema.org/draft-07/schema": "definitions",
    "https://json-schema.org/draft/2020-12/schema": "$defs",
}


ref_re = re.compile(r":ref:`(.*?)(\s?<.*>)?`")
# Non-greedy on BOTH the label and the URL: a description may contain several
# `text <url>`_ links, and a greedy URL group would swallow everything from the
# first '<' to the last '>`_', collapsing all links into one broken match.
link_re = re.compile(r"`(.*?)\s?\<(.*?)\>`_")
curie_re = re.compile(r"(\S+):(\S+)")
defs_re = re.compile(r"#/(\$defs|definitions)/.*")

maturity_levels = {"deprecated": 0, "draft": 1, "trial use": 2, "normative": 3}


class LostIriReferenceWarning(UserWarning):
    """A property that a parent or composed base declares as
    iriReference-capable (``oneOf``/``anyOf`` including a reference to
    ``iriReference``) gets narrowed, by an inheriting or composing class's
    own override, to a schema that no longer offers that alternative."""


class YamlSchemaProcessor:
    """Load a source schema and resolve its dependencies for schema and documentation generation."""

    def __init__(self, schema_fp, root_fp=None):
        """Load, configure, and process a source and its dependencies.

        :param schema_fp: Source YAML file.
        :param root_fp: Root source path when loading an import.
        :raises OSError: If a source or configuration file cannot be read.
        :raises yaml.YAMLError: If the YAML is invalid.
        :raises TypeError: If configuration mappings have invalid types.
        :raises ValueError: If a version, import, or schema constraint is invalid.
        :raises KeyError: If a required schema field or definition is missing.
        """
        # Resolved so schema_fp is canonical everywhere it's compared (e.g. a
        # diamond import reaching the same file via two different relative
        # routes must compare equal -- see _register_import_for_merge).
        self.schema_fp = Path(schema_fp).resolve()
        self.imported = root_fp is not None
        self.root_schema_fp = root_fp
        self.raw_schema = self.load_schema(schema_fp)
        apply_metaschema_config(self)

        self.id = self.raw_schema["$id"]
        self.yaml_key = self.raw_schema.get("yaml-target", "yaml")
        self.json_key = self.raw_schema.get("json-target", "json")
        self.defs_key = self.raw_schema.get("def-target", "def")
        # A ``XXX-profile-source.yaml`` file contributes ``XXX`` as a sub-namespace:
        # its outputs live under ``<parent>/{yaml,json,def}/XXX`` (nested inside the
        # shared output dirs, not as sibling top-level folders) and every class $id
        # is ``.../<version>/json/XXX/<Class>``. XXX is taken from the filename and
        # must match the $id's final path segment.
        self.sub_namespace = self._get_profile_subnamespace()
        parent = self.schema_fp.parent
        # schema_root_name = str(self.schema_fp.stem)[:-7]  # removes "-source"

        def _output_path(key):
            """Locate the output directory for the current profile or base schema.

            :param key: Directory name for an output format.
            :return: Directory under the source folder.
            """
            return parent / key / self.sub_namespace if self.sub_namespace else parent / key

        self.yaml_fp = _output_path(self.yaml_key)
        self.json_fp = _output_path(self.json_key)
        self.def_fp = _output_path(self.defs_key)
        # self.def_fp = self.schema_fp.parent / self.raw_schema.get('def-target', f'def/{schema_root_name}')
        self.namespaces = self.raw_schema.get("namespaces", [])
        self.schema_def_keyword = SCHEMA_DEF_KEYWORD_BY_VERSION[self.raw_schema["$schema"]]
        self.raw_defs = self.raw_schema.get(self.schema_def_keyword, None)
        self.imports = {}
        self.import_dependencies()
        self.strict = self.raw_schema.get("strict", False)
        self.enforce_ordered = self.raw_schema.get("enforce_ordered", self.strict)
        self._initialize_from_raw_schema()

    _PROFILE_SUFFIX = "-profile-source.yaml"
    # Internal marker set on a sealed class's raw def once its oneOf has been
    # derived -- see _resolve_sealed_classes. Stripped in remove_source_only_annotations.
    _SEALED_MARKER = "_sealed_derived_oneOf"

    def _get_profile_subnamespace(self):
        """Sub-namespace ``XXX`` for a ``XXX-profile-source.yaml`` file, else None.

        Validates that the ``XXX`` taken from the filename matches the ``XXX`` in
        this schema's own ``$id`` (its final path segment); raises otherwise.

        :return: Profile name, or None for a base source.
        :raises ValueError: If the filename and schema ID disagree.
        """
        name = self.schema_fp.name
        if not name.endswith(self._PROFILE_SUFFIX):
            return None
        xxx_file = name[: -len(self._PROFILE_SUFFIX)]
        if not xxx_file:
            return None
        id_last = urlparse(self.id).path.rstrip("/").rsplit("/", 1)[-1]
        xxx_id = id_last[: -len(self._PROFILE_SUFFIX)] if id_last.endswith(self._PROFILE_SUFFIX) else id_last
        if xxx_id != xxx_file:
            raise ValueError(
                f"Profile source '{name}' has a sub-namespace '{xxx_file}' (from the "
                f"filename), but its $id's final path segment is '{id_last}', which "
                f"gives '{xxx_id}'. For an 'XXX-profile-source.yaml' file the 'XXX' "
                f"must be identical in the filename and the $id. Fix: set the $id's "
                f"last path segment to '{name}' (e.g. "
                f"'.../<version>/{name}')."
            )
        return xxx_file

    def _initialize_from_raw_schema(self):
        """Rebuild inheritance, processed definitions, and export data from the raw schema.

        :raises ValueError: If schema processing or validation fails.
        """
        self._resolve_sealed_classes()
        self.has_children_urls = {}
        self.has_children = {}
        self.build_inheritance_maps()
        self.has_protected_members = defaultdict(set)
        self.processed_schema = copy.deepcopy(self.raw_schema)
        self.defs = self.processed_schema.get(self.schema_def_keyword, None)
        self.processed_classes = set()
        self.process_schema()
        self.check_processed_schema()
        self.for_js = copy.deepcopy(self.processed_schema)
        self.remove_source_only_annotations()

    def _resolve_sealed_classes(self):
        """Inject an auto-derived ``oneOf`` into every ``sealed: true``
        abstract class, listing its concrete descendants (resolved
        transitively through ``inherits``). This makes a $ref/$refCurie to
        the class site-restrictive -- validating against one of a known,
        closed set of concrete subclasses -- instead of the open contract an
        abstract class has by default.

        Mutates ``self.raw_schema`` in place, before ``build_inheritance_maps``
        runs, so the injected ``oneOf`` is picked up by the existing container
        machinery (``is_container_class``, and generate_rst's composition rendering)
        exactly as if it had been hand-authored -- no separate code path
        needed for sealed classes anywhere downstream.

        Uses its own local "who inherits from whom" map rather than
        ``self.has_children`` (not built yet at this point in ``_initialize_from_raw_schema``)
        -- same-source only, matching ``build_inheritance_maps``'s own rule
        that a cross-source ``inherits: namespace:Class`` isn't registered.

        Idempotent: a class already resolved carries the internal
        ``_SEALED_MARKER`` key, so re-running this (``_initialize_from_raw_schema`` runs a
        second time from ``merge_imported_schemas()``) or merging in an
        already-resolved class from a *different* processor instance's
        ``raw_defs`` (``import_dependencies`` builds one instance per import
        edge, so the same class can be independently resolved more than
        once and then merged together) is a no-op rather than tripping the
        "already has oneOf" conflict guard against its own previously-derived
        oneOf. The marker lives on the dict itself (not instance state)
        specifically so it survives that cross-instance ``dict.update()``
        merge.
        """
        if self.raw_defs is None:
            return
        direct_children = defaultdict(set)
        for cls, cls_def in self.raw_defs.items():
            target = cls_def.get("inherits")
            if target and ":" not in target:
                direct_children[target].add(cls)

        def concrete_descendants(cls, seen):
            out = set()
            for child in direct_children.get(cls, ()):
                if child in seen:
                    continue
                seen.add(child)
                if self.raw_defs[child].get("abstract", False):
                    out |= concrete_descendants(child, seen)
                else:
                    out.add(child)
            return out

        for cls, cls_def in self.raw_defs.items():
            if not cls_def.get("sealed", False):
                continue
            if cls_def.get(self._SEALED_MARKER, False):
                continue
            if not cls_def.get("abstract", False):
                raise ValueError(
                    f"Class '{cls}' sets 'sealed: true' but is not abstract. "
                    "'sealed' restricts references to an abstract class's "
                    "concrete subclasses, so it's only meaningful on an "
                    f"abstract class. Fix: add 'abstract: true' to '{cls}', "
                    "or remove 'sealed'."
                )
            if "oneOf" in cls_def or "anyOf" in cls_def or "allOf" in cls_def:
                raise ValueError(
                    f"Class '{cls}' sets 'sealed: true' but also declares its "
                    "own 'oneOf'/'anyOf'/'allOf'. 'sealed' auto-derives that "
                    "union from the class's subclasses, so hand-authoring one "
                    f"at the same time is ambiguous. Fix: remove 'sealed' "
                    f"from '{cls}' to hand-author the union yourself, or "
                    "remove the hand-authored composition to let 'sealed' "
                    "derive it."
                )
            descendants = sorted(concrete_descendants(cls, {cls}))
            if not descendants:
                raise ValueError(
                    f"Class '{cls}' sets 'sealed: true' but has no concrete "
                    "subclasses (directly or transitively via 'inherits'). A "
                    "sealed class needs at least one concrete descendant, or "
                    "every reference to it becomes unsatisfiable. Fix: define "
                    f"a concrete class that inherits '{cls}', or remove "
                    "'sealed'."
                )
            cls_def["oneOf"] = [{"$ref": f"#/{self.schema_def_keyword}/{d}"} for d in descendants]
            cls_def[self._SEALED_MARKER] = True

    def build_inheritance_maps(self):
        """Index direct descendants by class name and reference.

        :raises ValueError: If a class or CURIE is malformed.
        """
        # For all classes:
        #   If an abstract class, register oneOf/anyOf enumerations
        #   If it inherits from a class, register the inheritance
        for cls, cls_def in self.raw_defs.items():
            cls_url = f"#/{self.schema_def_keyword}/{cls}"
            if self.is_container_class(cls):
                maps_to_urls = self.has_children_urls.get(cls_url, set())
                maps_to = self.has_children.get(cls, set())
                if "oneOf" in cls_def:
                    records = cls_def["oneOf"]
                elif "anyOf" in cls_def:
                    records = cls_def["anyOf"]
                elif "allOf" in cls_def:
                    records = cls_def["allOf"]
                else:
                    records = [{"$ref": cls_def["$ref"]}]
                for record in records:
                    if not isinstance(record, dict):
                        continue

                    if "$ref" in record:
                        mapped = record["$ref"]
                    elif "$refCurie" in record:
                        mapped = self.resolve_curie(record["$refCurie"])
                    maps_to_urls.add(mapped)
                    maps_to.add(mapped.split("/")[-1])
                self.has_children_urls[cls_url] = maps_to_urls
                self.has_children[cls] = maps_to
            if "inherits" in cls_def:
                target = cls_def["inherits"]
                if ":" in target:
                    continue  # Ignore mappings from definitions in other sources
                target_url = f"#/{self.schema_def_keyword}/{target}"
                maps_to_urls = self.has_children_urls.get(target_url, set())
                maps_to = self.has_children.get(target, set())
                maps_to_urls.add(cls_url)
                maps_to.add(cls)
                self.has_children_urls[target_url] = maps_to_urls
                self.has_children[target] = maps_to

    def get_all_descendants(self, cls):
        out = set()
        for descendant in self.has_children.get(cls, []):
            out.add(descendant)
            out.update(self.get_all_descendants(descendant))
        return out

    def merge_imported_schemas(self):
        """Merge imported definitions into this processor and rebuild the output schema.

        :raises ValueError: If an import name resolves to multiple files, classes collide,
            references are invalid, or the merged schema fails validation.
        """
        # Register dependencies before their importers. A diamond import can
        # reach the same source twice, so registration tracks resolved paths.
        self.import_locations = {}
        self.import_processors = {}
        self.import_process_order = []
        self._register_import_for_merge(self)

        # All classes share one definitions map after merging. Check names
        # before raw_defs.update() can silently replace an earlier definition.
        defined_classes = self.processed_classes
        for key in self.import_process_order:
            other = self.import_processors[key]
            duplicates = defined_classes & other.processed_classes
            if duplicates:
                names = ", ".join(sorted(duplicates))
                raise ValueError(f"Import {other.schema_fp} defines duplicate classes: {names}")

            defined_classes.update(other.processed_classes)

        # Every curie prefix declared anywhere in the merged content -- by
        # this source itself, or by any transitively-imported source -- must
        # now resolve locally, since everything lives in one flat document
        # after the merge. Curie prefixes (e.g. "gkm.core") are a distinct
        # namespace from import dependency names (e.g. "gkm-core"), so this
        # is keyed by ``namespaces:`` keys, not ``import_process_order``.
        for ns in self.raw_schema.get("namespaces", {}):
            self.namespaces[ns] = f"#/{self.schema_def_keyword}/"
        for key in self.import_process_order:
            other = self.import_processors[key]
            for ns in other.raw_schema.get("namespaces", {}):
                self.namespaces[ns] = f"#/{self.schema_def_keyword}/"
            self.raw_defs.update(other.raw_defs)

        # revise all class.inherits attributes from CURIE to local defs
        for cls in defined_classes:
            cls_inherits_prop = self.raw_defs[cls].get("inherits", "")
            if curie_re.match(cls_inherits_prop):
                self.raw_defs[cls]["inherits"] = cls_inherits_prop.split(":")[1]

            # check all class.properties match expected definitions style
            self.raw_defs[cls] = self._check_local_defs_property(self.raw_defs[cls])

        # clear imports
        self.imports = {}

        # update title
        self.raw_schema["title"] = self.raw_schema["title"] + "-Merged-Imports"

        # reprocess raw_schema
        self.raw_defs = self.raw_schema.get(self.schema_def_keyword, None)
        self._initialize_from_raw_schema()

    def _check_local_defs_property(self, obj):
        """Normalize local references in a definition to the root schema's keyword.

        :param obj: Definition or nested value to update in place.
        :return: The updated value.
        :raises ValueError: If a reference points outside local definitions.
        """
        try:
            for k, v in obj.items():
                if isinstance(v, dict):
                    obj[k] = self._check_local_defs_property(v)
                elif isinstance(v, list):
                    l = []  # noqa: E741
                    for element in v:
                        l.append(self._check_local_defs_property(element))
                    obj[k] = l
                elif isinstance(v, str) and k == "$ref":
                    match = defs_re.match(v)
                    if not match:
                        raise ValueError(f"Expected a local $ref under #/$defs/ or #/definitions/, got {v!r}")

                    if match.group(1) != self.schema_def_keyword:
                        obj[k] = re.sub(re.escape(match.group(1)), self.schema_def_keyword, v)
        except AttributeError:
            return obj
        return obj

    def _register_import_for_merge(self, proc, seen=None):
        """Register each dependency before the source that imports it.

        :param proc: Processor whose imports to traverse.
        :param seen: Resolved paths already visited in this traversal.
        :raises ValueError: If one import name refers to multiple files.
        """
        # ``seen`` memoizes which imported files have already had their own
        # import subtree walked, keyed by resolved schema_fp. A diamond (e.g.
        # cat-vrs importing both gkm-core directly and vrs, which itself
        # imports gkm-core) would otherwise re-descend into the same file's
        # imports once per distinct path that reaches it -- redundant, and
        # exponential on deeper graphs.
        if seen is None:
            seen = set()
        for name, other in proc.imports.items():
            if other.schema_fp not in seen:
                seen.add(other.schema_fp)
                self._register_import_for_merge(other, seen)
            if name in self.import_locations:
                # check that all imports from imported point to same locations
                if self.import_locations[name] != other.schema_fp:
                    raise ValueError(
                        f"Import name {name!r} resolves to two different files: "
                        f"{self.import_locations[name]} and {other.schema_fp}. Fix: use the same import "
                        f"path for {name!r} everywhere it's imported."
                    )
            else:
                self.import_locations[name] = other.schema_fp
                self.import_processors[name] = other
                self.import_process_order.append(name)
        return

    @staticmethod
    def load_schema(schema_fp):
        with open(schema_fp) as f:
            schema = yaml.load(f, Loader=yaml.SafeLoader)
        return schema

    def import_dependencies(self):
        for dependency in self.raw_schema.get("imports", []):
            fp = Path(self.raw_schema["imports"][dependency])
            if not fp.is_absolute():
                base_path = self.schema_fp.parent
                fp = base_path.joinpath(fp)
            # Resolve so the same underlying file reached via two different
            # relative routes (e.g. a diamond import) compares equal by path
            # rather than by the literal (unnormalized) string used to reach it.
            fp = fp.resolve()
            if self.imported:
                root_fp = self.root_schema_fp
            else:
                root_fp = self.schema_fp
            self.imports[dependency] = YamlSchemaProcessor(fp, root_fp=root_fp)

    def process_schema(self):
        if self.defs is None:
            return

        for schema_class in self.defs:
            self.process_schema_class(schema_class)

    def check_processed_schema(self):
        for cls in self.processed_classes:
            cls_def = self.defs[cls]
            if "inherits" in cls_def:
                inherited_cls_name = cls_def["inherits"]
                if ":" in inherited_cls_name:
                    namespace, inherited_cls_split_name = inherited_cls_name.split(":")
                    inherited_cls_def = self.imports[namespace].defs[inherited_cls_split_name]
                else:
                    inherited_cls_def = self.defs[inherited_cls_name]
                if "maturity" not in cls_def:
                    raise ValueError(
                        f"Class '{cls}' is missing the required 'maturity' field. "
                        f"Fix: add 'maturity' to '{cls}' with one of "
                        f"{sorted(maturity_levels)}."
                    )
                if "maturity" not in inherited_cls_def:
                    raise ValueError(
                        f"Parent class '{inherited_cls_name}' (inherited by '{cls}') "
                        "is missing the required 'maturity' field. Fix: add "
                        f"'maturity' to '{inherited_cls_name}'."
                    )
                if maturity_levels[inherited_cls_def["maturity"]] < maturity_levels[cls_def["maturity"]]:
                    raise ValueError(
                        f"Class '{cls}' has maturity '{cls_def['maturity']}', which "
                        f"is more mature than its parent '{inherited_cls_name}' "
                        f"('{inherited_cls_def['maturity']}'). A subclass may not be "
                        "more mature than the class it inherits from. Fix: lower the "
                        f"maturity of '{cls}' to at most '{inherited_cls_def['maturity']}', "
                        f"or raise the maturity of '{inherited_cls_name}'."
                    )

    def is_abstract_class(self, schema_class):
        """Check whether the class is marked abstract.

        :param schema_class: Local or namespace-qualified class name.
        :return: True if the class is marked abstract.
        :raises KeyError: If the namespace or class is unknown.
        :raises ValueError: If the class name has multiple namespace separators.
        """
        schema_class_def, _ = self.get_local_or_inherited_class(schema_class, raw=True)
        return bool(schema_class_def.get("abstract", False))

    def is_container_class(self, schema_class):
        """Check whether the class is abstract and composed with oneOf, anyOf, or allOf.

        :param schema_class: Local or namespace-qualified class name.
        :return: True if the class is abstract and composed with oneOf, anyOf, or allOf.
        :raises KeyError: If the namespace or class is unknown.
        :raises ValueError: If the class name has multiple namespace separators.
        """
        cls_def, _ = self.get_local_or_inherited_class(schema_class, raw=True)
        return self.is_abstract_class(schema_class) and ("oneOf" in cls_def or "anyOf" in cls_def or "allOf" in cls_def)

    def is_protected_class(self, schema_class):
        """Check whether the class is owned by another class via protectedClassOf.

        :param schema_class: Local or namespace-qualified class name.
        :return: True if the class is owned by another class via protectedClassOf.
        :raises KeyError: If the namespace or class is unknown.
        :raises ValueError: If the class name has multiple namespace separators.
        """
        schema_class_def, _ = self.get_local_or_inherited_class(schema_class, raw=True)
        return "protectedClassOf" in schema_class_def

    def is_ga4gh_identifiable_class(self, schema_class):
        """Check whether the class is assigned a GA4GH identifier prefix.

        :param schema_class: Local or namespace-qualified class name.
        :return: True if the class is assigned a GA4GH identifier prefix.
        :raises KeyError: If the namespace or class is unknown.
        :raises ValueError: If the class name has multiple namespace separators.
        """
        schema_class_def, _ = self.get_local_or_inherited_class(schema_class, raw=True)
        return "ga4gh" in schema_class_def and "prefix" in schema_class_def["ga4gh"]

    def is_passthrough_class(self, schema_class):
        """Check whether the class is abstract and inherits without declaring properties.

        :param schema_class: Local or namespace-qualified class name.
        :return: True if the class is abstract and inherits without declaring properties.
        :raises KeyError: If the namespace or class is unknown.
        :raises ValueError: If the class name has multiple namespace separators.
        """
        if not self.is_abstract_class(schema_class):
            return False
        raw_class_definition, _ = self.get_local_or_inherited_class(schema_class, raw=True)
        if "properties" not in raw_class_definition and raw_class_definition.get("inherits", False):
            return True
        return False

    def is_primitive_class(self, schema_class):
        """Check whether the class is declared with a type other than object or abstract.

        :param schema_class: Local or namespace-qualified class name.
        :return: True if the class is declared with a type other than object or abstract.
        :raises KeyError: If the namespace or class is unknown.
        :raises ValueError: If the class name has multiple namespace separators.
        """
        schema_class_def, _ = self.get_local_or_inherited_class(schema_class, raw=True)
        schema_class_type = schema_class_def.get("type", "abstract")
        if schema_class_type not in ["abstract", "object"]:
            return True
        return False

    def is_subclass(self, schema_class, parent_class):
        """Check membership in the parent class's concrete descendants.

        :param schema_class: Local candidate class name.
        :param parent_class: Local parent class name.
        :return: Whether the candidate is a leaf reachable from the parent.
        """
        schema_class_fragment = f"#/{self.schema_def_keyword}/{schema_class}"
        parent_class_fragment = f"#/{self.schema_def_keyword}/{parent_class}"
        children = self.concretize_class_reference(parent_class_fragment)
        return schema_class_fragment in children

    def write_schema_json(self, stream):
        """Write the export schema as JSON.

        :param stream: Destination text stream.
        :raises OSError: If writing fails.
        """
        json.dump(self.for_js, stream, indent=3, sort_keys=False)

    def write_schema_yaml(self, stream):
        """Write the export schema as YAML.

        :param stream: Destination text stream.
        :raises OSError: If writing fails.
        """
        yaml.dump(self.for_js, stream, sort_keys=False)

    def resolve_curie(self, curie):
        if ":" not in curie:
            raise ValueError(
                f"CURIE reference {curie!r} is not of the form '<namespace>:"
                "<identifier>'. Fix: use a declared namespace prefix, e.g. "
                "'vrs:Variation'."
            )
        namespace, identifier = curie.split(":")
        if namespace not in self.namespaces:
            known = sorted(self.namespaces) or ["<none declared>"]
            raise ValueError(
                f"CURIE reference {curie!r} uses the undeclared namespace "
                f"'{namespace}'. Known namespaces: {known}. Fix: add '{namespace}' "
                f"to the 'namespaces' block of '{self.schema_fp.name}' (mapping it "
                "to the target schema's '#/$defs/'), or correct the prefix."
            )
        return self.namespaces[namespace] + identifier

    def process_property_references(self, raw_node, processed_node):
        """Expand CURIEs and adjust imported references in the processed property tree.

        :param raw_node: Original schema fragment.
        :param processed_node: Corresponding fragment to update in place.
        :raises ValueError: If a CURIE is invalid or a reference is ambiguous.
        """
        if isinstance(raw_node, dict):
            for k, v in raw_node.items():
                if k.endswith("Curie"):
                    new_k = k[:-5]
                    processed_node[new_k] = self.resolve_curie(v)
                    del processed_node[k]
                elif k == "$ref":
                    if not v.startswith("#/"):
                        raise ValueError(
                            f"Ambiguous $ref {v!r} in '{self.schema_fp.name}'. A '$ref' value must be a local "
                            f"reference starting with '#/{self.schema_def_keyword}/' (e.g. "
                            f"'#/{self.schema_def_keyword}/{v.rsplit('/', 1)[-1].split('.')[0] or 'MyClass'}'). "
                            "Fix: for a reference to a class in another schema, use "
                            "'$refCurie: <namespace>:<Class>' instead."
                        )
                    if self.imported:
                        # TODO: fix below hard-coded name convention, yuck.
                        rel_root = self.schema_fp.parent.relative_to(self.root_schema_fp.parent, walk_up=True)
                        schema_stem = self.schema_fp.stem.split("-")[0]
                        processed_node[k] = str(rel_root / f"{schema_stem}.json{v}")
                else:
                    self.process_property_references(raw_node[k], processed_node[k])
        elif isinstance(raw_node, list):
            for raw_item, processed_item in zip(raw_node, processed_node):
                self.process_property_references(raw_item, processed_item)
        return

    def get_local_or_inherited_class(self, schema_class, raw=False):
        components = schema_class.split(":")
        if len(components) == 1:
            inherited_class_name = components[0]
            if raw:
                inherited_class = self.raw_schema[self.schema_def_keyword][inherited_class_name]
            else:
                self.process_schema_class(inherited_class_name)
                inherited_class = self.processed_schema[self.schema_def_keyword][inherited_class_name]
            proc = self
        elif len(components) == 2:
            inherited_class_name = components[1]
            proc = self.imports[components[0]]
            if raw:
                inherited_class = proc.raw_schema[proc.schema_def_keyword][inherited_class_name]
            else:
                inherited_class = proc.processed_schema[proc.schema_def_keyword][inherited_class_name]
        else:
            raise ValueError(
                f"Class reference {schema_class!r} has too many ':' separators. "
                "Fix: use either a local class name ('MyClass') or a single "
                "namespaced reference ('namespace:MyClass')."
            )
        return inherited_class, proc

    def get_class_uri(self, schema_class, mode):
        abs_path = self.get_absolute_class_path(schema_class, mode)
        parsed_url = urlparse(self.id)
        return f"{parsed_url.scheme}://{parsed_url.netloc}{abs_path}"

    def get_absolute_class_path(self, schema_class, mode):
        """Build the class URL path, including any profile and protected-class fragment.

        :param schema_class: Name of the exported or protected class.
        :param mode: Output format, either json or yaml.
        :return: Absolute path within the schema namespace.
        :raises ValueError: If the output format is unsupported.
        """
        if mode == "json":
            export_key = self.json_key
        elif mode == "yaml":
            export_key = self.yaml_key
        else:
            raise ValueError("mode must be json or yaml")
        if self.is_protected_class(schema_class):
            frag_containing_class = self.raw_defs[schema_class]["protectedClassOf"]
            class_ref = f"{frag_containing_class}#/{self.schema_def_keyword}/{schema_class}"
        else:
            class_ref = schema_class
        parsed_url = urlparse(self.id)
        parsed_id_path = parsed_url.path
        base = Path(parsed_id_path).parent
        # Profile sources inject their sub-namespace after the export key so
        # class $ids read ``.../<version>/json/XXX/<Class>``.
        if self.sub_namespace:
            revised_path = base.joinpath(export_key, self.sub_namespace, class_ref)
        else:
            revised_path = base.joinpath(export_key, class_ref)
        return str(revised_path)

    def _build_iri_reference_registry(self) -> dict:
        """Map class name -> (raw_def, owning_processor), across this
        processor and its transitive imports. Class names are assumed
        unique across the whole merged system. Used only by the
        LostIriReferenceWarning check below -- kept self-contained here
        (deliberately not shared with generate_rst.py's own _class_registry) so this
        check has no dependency on the rendering module.

        :return: Class names mapped to raw definitions and their owning processors.
        """
        cached = getattr(self, "_lost_irireference_registry", None)
        if cached is not None:
            return cached
        registry: dict = {}

        def collect(proc, seen):
            """Register definitions once per processor across the import graph.

            :param proc: Processor to visit.
            :param seen: Identities of processors already visited.
            """
            if id(proc) in seen:
                return
            seen.add(id(proc))
            for name, raw_def in (proc.raw_defs or {}).items():
                registry.setdefault(name, (raw_def, proc))
            for imported in proc.imports.values():
                collect(imported, seen)

        collect(self, set())
        self._lost_irireference_registry = registry
        return registry

    def _effective_raw_properties(self, class_name: str, _seen: frozenset = frozenset()) -> dict:
        """Collect direct, inherited, and composed properties for reference checks.

        :param class_name: Class to resolve in the source and its imports.
        :param _seen: Classes already visited on the current inheritance path.
        :return: Effective property schemas, or an empty mapping for unknown or repeated classes.
        """
        registry = self._build_iri_reference_registry()
        if class_name in _seen or class_name not in registry:
            return {}
        raw_def, _owner = registry[class_name]
        effective: dict = {}
        inherits = raw_def.get("inherits")
        if isinstance(inherits, str):
            parent_name = inherits.rsplit(":", 1)[-1]
            effective.update(self._effective_raw_properties(parent_name, _seen | {class_name}))
        # Own properties specialize inherited ones (an annotation-only override
        # keeps the parent's constraints) rather than replacing them.
        for name, schema in raw_def.get("properties", {}).items():
            if isinstance(effective.get(name), dict) and isinstance(schema, dict):
                merged = copy.deepcopy(effective[name])
                merge_inherited_property(merged, schema)
                effective[name] = merged
            else:
                effective[name] = schema
        for member in raw_def.get("allOf", []):
            if not isinstance(member, dict):
                continue
            contributed = {}
            base_name = ref_or_curie_target(member)
            if base_name:
                contributed.update(self._effective_raw_properties(base_name, _seen | {class_name}))
            contributed.update(member.get("properties", {}))
            # allOf intersects every member, so each contribution composes
            # with (rather than replaces) what earlier members established.
            for name, schema in contributed.items():
                effective[name] = compose_property(effective[name], schema) if name in effective else schema
        return effective

    def _warn_on_lost_iri_reference(self, schema_class: str, raw_class_def: dict) -> None:
        """Warn when a local allOf constraint excludes iriReference from a base property.

        Every allOf member must validate. A local restriction can exclude external
        references even when the base still lists them as an alternative.

        :param schema_class: Class name to include in the warning.
        :param raw_class_def: Unprocessed class definition to inspect.
        """
        # Inheritance merges overrides into one property. With allOf the base
        # and local schemas stay separate, so a valid local restriction can
        # silently rule out iriReference even when the base still allows it.
        base_props: dict = {}
        local_overrides: dict = {}
        for member in raw_class_def.get("allOf", []):
            if not isinstance(member, dict):
                continue
            base_name = ref_or_curie_target(member)
            if base_name:
                for name, schema in self._effective_raw_properties(base_name).items():
                    base_props.setdefault(name, schema)
            if "properties" in member:
                local_overrides.update(member["properties"])
        for prop, override_schema in local_overrides.items():
            # A property narrowed to boolean schema false is deliberately
            # forbidden, not an accidental loss of iriReference.
            if prop not in base_props or override_schema is False:
                continue
            # Compare against the composed result, not the bare override: an
            # override that only annotates (or narrows just 'items') keeps
            # whatever the base offers where it doesn't constrain.
            composed = compose_property(base_props[prop], override_schema)
            if supports_iri_reference(base_props[prop]) and not supports_iri_reference(composed):
                warnings.warn(
                    f"'{schema_class}.{prop}' composes a base that offers 'iriReference' "
                    "for this property, but this class's own narrowing no longer does "
                    "(JSON Schema's allOf intersects every member's constraints, so this "
                    "silently excludes iriReference regardless of what the base allows). "
                    "Fix: add iriReference back as an alternative in the local override "
                    "(e.g. 'oneOf: [<narrowed-type>, iriReference]') if external "
                    "references should still be permitted here, or disregard if excluding "
                    "it here is intentional.",
                    LostIriReferenceWarning,
                    stacklevel=2,
                )

    def process_schema_class(self, schema_class):
        """Validate a class and resolve its inherited properties and references in place.

        :param schema_class: Name of a class in this source.
        :raises KeyError: If the class is missing from the source definitions.
        :raises ValueError: If the class violates schema rules or a reference cannot be resolved.
        """
        raw_class_def = self.raw_schema[self.schema_def_keyword][schema_class]
        if schema_class in self.processed_classes:
            return
        processed_class_def = self.processed_schema[self.schema_def_keyword][schema_class]

        # Check GKS maturity model on all schemas
        if "maturity" not in processed_class_def:
            raise ValueError(
                f"Class '{schema_class}' is missing the required 'maturity' field. "
                f"Fix: add a 'maturity' key to '{schema_class}' with one of "
                f"{sorted(maturity_levels)}, e.g. 'maturity: trial use'."
            )
        if processed_class_def["maturity"] not in maturity_levels:
            raise ValueError(
                f"Class '{schema_class}' has an invalid maturity "
                f"'{processed_class_def['maturity']}'. Fix: set 'maturity' on "
                f"'{schema_class}' to one of {sorted(maturity_levels)}."
            )

        if self.is_protected_class(schema_class):
            containing_class = self.raw_defs[schema_class]["protectedClassOf"]
            self.has_protected_members[containing_class].add(schema_class)
            if containing_class in self.has_children:
                for descendant in self.get_all_descendants(containing_class):
                    self.has_protected_members[descendant].add(schema_class)

        if self.is_primitive_class(schema_class):
            # Primitive/type-alias classes (e.g. array aliases) skip the
            # property/composition ref passes below, but may still carry nested
            # $refCurie/$ref values (e.g. under 'items'/'contains'/'anyOf').
            # Resolve them here so they don't leak unresolved into the schema.
            self.process_property_references(raw_class_def, processed_class_def)
            self.processed_classes.add(schema_class)
            return
        inherited_properties = {}
        inherited_required = set()
        inherits = processed_class_def.get("inherits", None)
        if inherits is not None:
            inherited_class, proc = self.get_local_or_inherited_class(inherits)
            # Inherit the parent's properties / required. Abstract and concrete
            # classes alike carry their members under 'properties' / 'required';
            # inheritance currently assumes an abstract parent.
            inherited_properties |= copy.deepcopy(inherited_class.get("properties", {}))
            inherited_required |= set(inherited_class.get("required", []))

            # inherit ga4gh keys
            if "ga4gh" in processed_class_def or "ga4gh" in inherited_class:
                if "ga4gh" not in processed_class_def:
                    if not self.is_abstract_class(schema_class):
                        raise ValueError(
                            f"Concrete class '{schema_class}' inherits a 'ga4gh' "
                            f"identifier config from '{inherits}' but does not define "
                            "its own 'ga4gh.prefix'. A concrete GA4GH-identifiable "
                            "class needs its own prefix. Fix: add a 'ga4gh' block to "
                            f"'{schema_class}' with a 'prefix' (e.g. 'ga4gh:\\n  "
                            "prefix: XX\\n  inherent: [type, ...]')."
                        )
                    processed_class_def["ga4gh"] = copy.deepcopy(inherited_class["ga4gh"])
                elif "ga4gh" not in inherited_class:
                    pass
                else:
                    ga4gh_inherent = set(inherited_class["ga4gh"]["inherent"])
                    ga4gh_inherent |= set(processed_class_def["ga4gh"].get("inherent", []))
                    processed_class_def["ga4gh"]["inherent"] = sorted(ga4gh_inherent)

        # Abstract and concrete classes both store members under properties/required.
        prop_k = "properties"
        req_k = "required"
        raw_class_properties = raw_class_def.get(prop_k, {})  # Nested inheritance!
        processed_class_properties = processed_class_def.get(prop_k, {})
        processed_class_required = set(processed_class_def.get(req_k, []))
        # Process refs
        self.process_property_references(raw_class_properties, processed_class_properties)
        # Resolve refs nested inside any class-level composition keyword. This is
        # not gated on is_container_class(): concrete allOf/anyOf/oneOf-composed
        # classes (the recipes/profiles) carry $refCurie values here too, and
        # gating left them unresolved (they leaked into the emitted schema).
        for key in ("allOf", "anyOf", "oneOf"):
            if key in raw_class_def:
                self.process_property_references(raw_class_def[key], processed_class_def[key])
        if "allOf" in raw_class_def:
            self._warn_on_lost_iri_reference(schema_class, raw_class_def)

        specialized = []
        for prop, prop_attribs in processed_class_properties.items():
            # 'extends' no longer exists. A subclass specializes an inherited
            # property by redeclaring it under the same name; it cannot rename.
            if "extends" in prop_attribs:
                raise ValueError(
                    f"Property '{schema_class}.{prop}' uses 'extends: "
                    f"{prop_attribs['extends']!r}', which is no longer supported. "
                    "Properties are inherited and specialized by matching the "
                    "inherited property's name, and inherited properties cannot be "
                    f"renamed. Fix: remove the 'extends' key from '{prop}'. If you "
                    f"were renaming '{prop_attribs['extends']}' to '{prop}', instead "
                    f"declare '{prop}' under the inherited name '{prop_attribs['extends']}'."
                )
            # Specialize an inherited property of the same name (subclass attributes
            # win). Merge in place so the property keeps the position it holds in
            # the superclass; only genuinely new subclass properties are appended.
            if prop in inherited_properties:
                merged = inherited_properties[prop]
                # Schema covariance: a parent schema must still validate a
                # subclass instance. A subclass may narrow/annotate an inherited
                # property (add constraints, refine description/comment/array
                # sizes) but may not change its type, const, or default (nor
                # rename it). Adding one of these where the parent has none is a
                # narrowing and is allowed.
                for guarded in ("type", "const", "default"):
                    if guarded in merged and guarded in prop_attribs and merged[guarded] != prop_attribs[guarded]:
                        raise ValueError(
                            f"Property '{schema_class}.{prop}' changes the inherited "
                            f"'{guarded}' from {merged[guarded]!r} to "
                            f"{prop_attribs[guarded]!r}. This breaks schema covariance: "
                            f"a parent schema must validate every subclass instance, "
                            f"but changing '{guarded}' makes some subclass instances "
                            "invalid against the parent. Fix: remove the conflicting "
                            f"'{guarded}' from '{schema_class}.{prop}' (a subclass may "
                            "only add constraints, or refine description/$comment/array "
                            f"sizes). If '{schema_class}' genuinely needs a different "
                            f"'{guarded}', define '{prop}' as a new property rather than "
                            "inheriting it."
                        )
                had_irireference = supports_iri_reference(merged)
                # reconcile polymorphic refs when the subclass narrows the type
                merge_inherited_property(merged, prop_attribs)
                if had_irireference and not supports_iri_reference(merged):
                    warnings.warn(
                        f"'{schema_class}.{prop}' narrows an inherited property that "
                        "offered 'iriReference' as an alternative, but this class's own "
                        "override no longer does. Fix: add iriReference back as an "
                        "alternative (e.g. 'oneOf: [<narrowed-type>, iriReference]') if "
                        "external references should still be permitted here, or "
                        "disregard if excluding it here is intentional.",
                        LostIriReferenceWarning,
                        stacklevel=2,
                    )
                specialized.append(prop)
            # Validate required array attribute for GKS specs
            if self.enforce_ordered and prop_attribs.get("type", "") == "array":
                if "ordered" not in prop_attribs:
                    raise ValueError(
                        f"Array property '{schema_class}.{prop}' is missing the "
                        "required 'ordered' attribute (required because this schema "
                        "is strict / enforce_ordered). Fix: add 'ordered: true' if "
                        "element order is meaningful, otherwise 'ordered: false'."
                    )
                if not isinstance(prop_attribs["ordered"], bool):
                    raise ValueError(
                        f"Array property '{schema_class}.{prop}' has a non-boolean "
                        f"'ordered' value ({prop_attribs['ordered']!r}). "
                        "Fix: set 'ordered' to a YAML boolean, 'true' or 'false'."
                    )
            if self.strict and prop_attribs.get("type", "") == "object":
                if prop_attribs.get("additionalProperties", None) is None:
                    raise ValueError(
                        f"Object property '{schema_class}.{prop}' must declare "
                        "'additionalProperties' (required because this schema is "
                        "strict). Fix: add 'additionalProperties: false' to close the "
                        "object, or 'additionalProperties: true' to allow extra keys."
                    )
        # Drop specialized props from the subclass set so they aren't appended a
        # second time; the merged value already lives in its inherited position.
        for prop in specialized:
            del processed_class_properties[prop]

        # Validate class structures for GKS specs. Concrete classes omit
        # 'type' in source; the processor injects "type": "object" so every
        # emitted class (abstract and concrete alike) is a valid object schema.
        processed_class_def["type"] = "object"
        if self.is_ga4gh_identifiable_class(schema_class):
            prefix = processed_class_def["ga4gh"]["prefix"]
            if not isinstance(prefix, str) or prefix == "":
                raise ValueError(
                    f"GA4GH-identifiable class '{schema_class}' has an invalid "
                    f"'ga4gh.prefix' ({prefix!r}). Fix: set 'ga4gh.prefix' on "
                    f"'{schema_class}' to a non-empty string, e.g. 'prefix: VA'."
                )
            inherent = processed_class_def["ga4gh"]["inherent"]
            if len(inherent) < 2:
                raise ValueError(
                    f"GA4GH-identifiable class '{schema_class}' defines "
                    f"{len(inherent)} inherent propert(ies) ({inherent}) but at "
                    "least 2 are required (the computed identifier must be defined "
                    "by 'type' plus at least one other property). Fix: add the "
                    "identifying properties to 'ga4gh.inherent' on "
                    f"'{schema_class}'."
                )
            if "type" not in inherent:
                raise ValueError(
                    f"GA4GH-identifiable class '{schema_class}' omits 'type' from "
                    f"'ga4gh.inherent' ({inherent}). The class type must contribute "
                    "to the computed identifier. Fix: add 'type' to "
                    f"'ga4gh.inherent' on '{schema_class}'."
                )

        # Emit 'properties'/'required' only when non-empty. An empty
        # 'properties: {}' / 'required: []' is valid Draft 2020-12 but pure
        # noise on property-less/requirement-less classes (e.g. Element,
        # Condition, allOf-composed recipes whose members live under allOf).
        merged_properties = inherited_properties | processed_class_properties
        if merged_properties:
            processed_class_def[prop_k] = merged_properties
        else:
            processed_class_def.pop(prop_k, None)
        merged_required = sorted(inherited_required | processed_class_required)
        if merged_required:
            processed_class_def[req_k] = merged_required
        else:
            processed_class_def.pop(req_k, None)
        # Close concrete classes only. Abstract classes are left open (no
        # additionalProperties keyword): JSON Schema already allows extra
        # properties by default, and emitting additionalProperties: true would
        # mark every property "evaluated", defeating unevaluatedProperties: false
        # on any concrete class that composes the abstract class via allOf.
        if self.strict and not self.is_abstract_class(schema_class):
            # allOf/anyOf/oneOf-composed classes need the composition-aware
            # 'unevaluatedProperties'; plain 'additionalProperties' is blind to
            # properties introduced via those applicators and would reject them.
            if any(applicator in processed_class_def for applicator in ("allOf", "anyOf", "oneOf")):
                processed_class_def["unevaluatedProperties"] = False
            else:
                processed_class_def["additionalProperties"] = False
        self.processed_classes.add(schema_class)

    @staticmethod
    def _scrub_rst_markup(string):
        string = ref_re.sub(r"\g<1>", string)
        string = link_re.sub(r"[\g<1>](\g<2>)", string)
        string = string.replace("\n", " ")
        return string

    @staticmethod
    def _strip_key(node, key):
        """Recursively delete every occurrence of ``key`` from a nested
        dict/list structure (mutates in place)."""
        if isinstance(node, dict):
            node.pop(key, None)
            for value in node.values():
                YamlSchemaProcessor._strip_key(value, key)
        elif isinstance(node, list):
            for item in node:
                YamlSchemaProcessor._strip_key(item, key)

    def remove_source_only_annotations(self):
        """Strip source metadata and RST markup from the export copy in place."""
        self.for_js.pop("namespaces", None)
        self.for_js.pop("strict", None)
        self.for_js.pop("enforce_ordered", None)
        self.for_js.pop("imports", None)
        # `$comment` is an internal, source-only annotation: it stays in the
        # *-source.yaml but is stripped from the emitted JSON Schema wherever it
        # appears (class level, properties, or nested composition branches).
        self._strip_key(self.for_js, "$comment")
        for schema_class, schema_definition in self.for_js.get(self.schema_def_keyword, {}).items():
            # Every class (abstract included) is emitted as its own JSON
            # Schema, and $refs stay direct -- unless the class opted into
            # `sealed`, in which case `_resolve_sealed_classes` already
            # rewrote it to a `oneOf` of its concrete descendants before this
            # runs. Strip metaschema-only keywords that are not valid JSON
            # Schema.
            schema_definition.pop("inherits", None)
            schema_definition.pop("protectedClassOf", None)
            # `abstract` is preserved (as `true`) only on classes that are
            # actually abstract, so a consumer of the per-class JSON can tell
            # abstract and concrete classes apart without cross-referencing
            # the source YAML. It's not a standard JSON Schema keyword, but
            # unknown keywords are ignored by validators, not rejected.
            if not schema_definition.get("abstract", False):
                schema_definition.pop("abstract", None)
            # `sealed` is fully materialized into `oneOf` by this point, so
            # the flag itself carries no further information for a consumer
            # of the emitted schema.
            schema_definition.pop("sealed", None)
            schema_definition.pop(self._SEALED_MARKER, None)
            schema_definition.pop("header_level", None)
            if "description" in schema_definition:
                schema_definition["description"] = self._scrub_rst_markup(schema_definition["description"])
            if "properties" in schema_definition:
                for p, p_def in schema_definition["properties"].items():
                    if "description" in p_def:
                        p_def["description"] = self._scrub_rst_markup(p_def["description"])

    def concretize_class_reference(self, cls_url):
        """Follow inheritance and container edges to their leaves.

        :param cls_url: Class reference to expand.
        :return: Leaf references, including the input if it has no children.
        """
        # Still used by is_subclass to walk the inheritance/container tree.
        children = self.has_children_urls.get(cls_url, None)
        if children is None:
            return {cls_url}
        out = set()
        for child in children:
            out.update(self.concretize_class_reference(child))
        return out

    # Preserve the processor API used by existing product builds.
    build_inheritance_dicts = build_inheritance_maps
    merge_imported = merge_imported_schemas
    js_json_dump = write_schema_json
    js_yaml_dump = write_schema_yaml
    clean_for_js = remove_source_only_annotations
    process_property_tree_refs = process_property_references
    get_class_abs_path = get_absolute_class_path
    concretize_class_ref = concretize_class_reference
    class_is_subclass = is_subclass
    class_is_abstract = is_abstract_class
    class_is_container = is_container_class
    class_is_protected = is_protected_class
    class_is_ga4gh_identifiable = is_ga4gh_identifiable_class
    class_is_passthrough = is_passthrough_class
    class_is_primitive = is_primitive_class
