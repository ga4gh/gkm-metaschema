#!/usr/bin/env python3
"""Write a JSON Schema file for each exported class."""

import argparse
import copy
import json
import re
from pathlib import Path

from ga4gh.gkm.metaschema.tools.schema_processor import YamlSchemaProcessor

parser = argparse.ArgumentParser()
parser.add_argument("infile")


def _parse_reference(value: str, dest_path: Path) -> tuple[str, str, str]:
    """Parse a split schema reference.

    :param value: Reference string from a schema.
    :param dest_path: Output path used to identify the class in errors.
    :return: Artifact path, fragment, and class name.
    :raises ValueError: If the reference has multiple fragment markers or an invalid fragment.
    """
    ref, _, fragment = value.partition("#")
    if "#" in fragment:
        raise ValueError("Expected only one fragment operator.")

    if not fragment:
        return ref, fragment, ref.split("/")[-1].split(".")[0]

    match = re.match(r"(/\$defs|definitions)/(\w+)", fragment)
    if match is None:
        raise ValueError(f"Invalid $ref fragment in {value!r} while generating {dest_path.name}")

    return ref, fragment, match.group(2)


def _find_imported_class_owner(root_proc: YamlSchemaProcessor, class_name: str) -> YamlSchemaProcessor:
    """Find the last imported source that defines a class.

    :param root_proc: Processor whose imports are searched in reverse order.
    :param class_name: Referenced class to locate.
    :return: Processor that supplies the class.
    :raises ValueError: If no import defines the class.
    """
    for imported in reversed(root_proc.imports.values()):
        if class_name in imported.defs:
            return imported

    raise ValueError(f"Could not find {class_name} in processors")


def _rewrite_references(obj: object, dest_path: Path, root_proc: YamlSchemaProcessor, mode: str) -> object:
    """Rewrite references in a class, keeping its protected definitions local.

    :param obj: Schema value to traverse. Dictionaries are updated in place.
    :param dest_path: Output path whose filename identifies the containing class.
    :param root_proc: Processor that owns the class and its imports.
    :param mode: Output format, either "json" or "yaml".
    :return: The value with references redirected to the target artifacts.
    :raises ValueError: If a reference is malformed, an imported class is missing,
        or the output mode is invalid.
    """
    if isinstance(obj, list):
        return [_rewrite_references(item, dest_path, root_proc, mode) for item in obj]

    if not isinstance(obj, dict):
        return obj

    for key, value in obj.items():
        if key != "$ref":
            obj[key] = _rewrite_references(value, dest_path, root_proc, mode)
            continue

        ref, fragment, class_name = _parse_reference(value, dest_path)
        # The source that owns the target determines its export path. A profile
        # can reference a base class outside its own subdirectory.
        owner = _find_imported_class_owner(root_proc, class_name) if ref else root_proc

        # Protected classes live inside their owner's file. Only references
        # from that file can use a bare fragment such as #/$defs/Detail.
        if not ref and owner.is_protected_class(class_name):
            if owner.raw_defs[class_name]["protectedClassOf"] == dest_path.name:
                obj[key] = f"#{fragment}"
                return obj

        obj[key] = owner.get_absolute_class_path(class_name, mode)
    return obj


def write_split_schemas(root_proc: YamlSchemaProcessor, mode: str = "json") -> None:
    """Write one file per exported class, including its protected definitions.

    :param root_proc: Processor that supplies the definitions and output directories.
    :param mode: Select "json" or "yaml" output paths and reference targets.
    :raises ValueError: If the mode is invalid or a reference cannot be resolved.
    :raises OSError: If the output directory or a file cannot be written.
    """
    if mode == "json":
        fp = root_proc.json_fp
    elif mode == "yaml":
        fp = root_proc.yaml_fp
    else:
        raise ValueError("mode must be json or yaml")

    fp.mkdir(parents=True, exist_ok=True)
    kw = root_proc.schema_def_keyword

    for cls, definition in root_proc.for_js[kw].items():
        if root_proc.is_protected_class(cls):
            continue

        class_def = copy.deepcopy(definition)
        target_path = fp / f"{cls}"
        out_doc = copy.deepcopy(root_proc.for_js)

        protected = {
            name: copy.deepcopy(root_proc.defs[name])
            for name in root_proc.has_protected_members.get(cls, ())
            if root_proc.raw_defs[name]["protectedClassOf"] == cls
        }

        if protected:
            out_doc[kw] = _rewrite_references(protected, target_path, root_proc, mode)
        else:
            out_doc.pop(kw, None)

        class_def = _rewrite_references(class_def, target_path, root_proc, mode)
        out_doc.update(class_def)
        out_doc["title"] = cls
        out_doc["$id"] = root_proc.get_class_uri(cls, mode)

        with open(target_path, "w") as f:
            json.dump(out_doc, f, indent=3, sort_keys=False)
            f.write("\n")


def generate(source_file: Path) -> None:
    """Write a JSON Schema file for each exported class.

    :param source_file: Path to the source YAML.
    :raises OSError: If a file cannot be read or written.
    :raises ValueError: If schema validation fails.
    """
    processor = YamlSchemaProcessor(source_file)
    write_split_schemas(processor)


def cli() -> None:
    """Run the legacy single-source command.

    :raises SystemExit: For help or invalid arguments.
    """
    generate(Path(parser.parse_args().infile))


if __name__ == "__main__":
    cli()
