#!/usr/bin/env python3
"""Convert YAML on standard input to JSON on standard output."""

import json
import sys

import yaml


def cli() -> None:
    """Read one YAML document and print its JSON representation.

    :raises yaml.YAMLError: If the input is invalid YAML.
    :raises TypeError: If a value cannot be represented in JSON.
    """
    yaml_schema = yaml.load(sys.stdin, Loader=yaml.SafeLoader)
    json.dump(yaml_schema, sys.stdout, indent=3)


if __name__ == "__main__":
    cli()
