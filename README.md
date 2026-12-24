# gkm-metaschema


Tools and scripts for parsing the GA4GH Genomic Knowledge Standards (GKS) metaschemas.
The metaschema processor (MSP) converts
[JSON Schema Version 2020-12](https://json-schema.org/draft/2020-12/schema) in YAML to
reStructuredText (RST) and JSON files.

Currently used in:

* [GKM-Core](https://github.com/ga4gh/gkm-core)
* [VRS](https://github.com/ga4gh/vrs)
* [VA-Spec](https://github.com/ga4gh/va-spec/)
* [Cat-VRS](https://github.com/ga4gh/cat-vrs)

## Product builds and releases

Start with the [authoring guide](docs/schema-authoring/index.md) or the
[worked example](docs/example-workflow/index.md). Existing source-only builds
can keep their current layout. To manage versions across products, add
[product configuration](docs/schema-authoring/configuration.md) and follow
the [release guide](docs/release-management/release-prep.md).

To preview the guides locally, run Zensical from the repository root.

    python -m pip install -e '.[docs]'
    python -m scripts.build_docs
    zensical serve

## Metaschema processing model

A `*-source.yaml` document is JSON Schema 2020-12 with a few GKS conventions
the processor expands into standard JSON Schema. In brief:

* **Classes** are abstract (`abstract: true`) or concrete. A concrete class is
  either **inherited** (`inherits:` a parent, with members under
  `properties` / `required`) or **composed** (a top-level
  `allOf`/`anyOf`/`oneOf` — e.g. the VA/cat-vrs profiles and recipes). The
  processor injects `type: object`, and every class — abstract included — is
  emitted as its own schema.
* **Inheritance** copies the parent's `properties`/`required` into the child,
  **superclass-first**. A subclass **specializes** an inherited property by
  redeclaring it under the **same name**; the legacy `extends` keyword is
  **removed** and now raises an error.
* **Schema covariance (Liskov):** a parent schema must always validate a
  subclass instance. A subclass may narrow properties (add constraints), refine
  descriptions/comments/array sizes, and add properties — but it may **not**
  rename an inherited property or change its `type`/`const`/`default`
  (violations raise an error).
* **References** use local `$ref` fragments or `$refCurie` for imported classes.
  A reference to an abstract class stays direct. An abstract class can opt
  into `sealed: true` to derive its own `oneOf` of concrete descendants in
  the same source. MSP warns when specialization drops an inherited or
  composed `iriReference` alternative.
* **Closure** (with `strict: true`): concrete classes get
  `additionalProperties: false`; `allOf`/`anyOf`/`oneOf`-composed classes get
  `unevaluatedProperties: false`; abstract classes are left open.

The full, authoritative description — including known limitations — is in
**[METASCHEMA_BEHAVIOR.md](METASCHEMA_BEHAVIOR.md)**. Keep that document in sync
when processor behavior changes.

<details>
<summary><b>📊 Visual overview</b> — how the processor works (click to expand)</summary>

<br>

<a href="docs/assets/msp-explainer-light.png">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/msp-explainer-dark.png">
    <img
      width="900"
      alt="MSP expands inherited fields and produces per-class JSON Schema and RST. Optional product configuration supplies versions for reference checks and local release preparation."
      src="docs/assets/msp-explainer-light.png">
  </picture>
</a>

_Open the [light](docs/assets/msp-explainer-light.png) or [dark](docs/assets/msp-explainer-dark.png) figure at full resolution, or view the responsive HTML at [`docs/msp-explainer.html`](docs/msp-explainer.html)._

</details>

## Installing for development

### Prerequisites

* Python 3.12, 3.13, or 3.14. The Makefile defaults to 3.12.

### Installation Steps

Fork the repo at <https://github.com/ga4gh/gkm-metaschema>, and initialize a development
environment.

    git clone git@github.com:YOUR_GITHUB_ID/gkm-metaschema.git
    cd gkm-metaschema
    make devready
    source venv/3.12/bin/activate


Install the Git hooks and check the repository with prek:

    prek install
    prek run --all-files


### Testing

For an existing virtual environment, install the tools with `python -m pip install -e ".[dev,tests]"`.
Run the test suite with

    make test

## Building a product schema

MSP reads files ending in `-source.yaml`. For a source-only build, keep
imports and namespaces in the source. To manage versions across files,
put one `metaschema.yaml` in the product directory. For example, a repository
named `example` can use this layout.

```text
example/
├── schema/
│   ├── Makefile
│   └── example/
│       ├── metaschema.yaml
│       ├── example-source.yaml
│       ├── trial-profile-source.yaml
│       ├── Makefile
│       └── prune.mk
└── docs/                     # optional product documentation
    ├── Makefile
    └── source/
```

Copy the [build templates](templates/product-schema/README.md) into the
locations shown above. Run `make -C schema all` from the product root.
The templates use the product config and update managed source versions
before generation. To inspect changes first, run the read-only check below.

The `ga4gh.gkm.metaschema` package installs the `gkm-msp` command.
Run `gkm-msp --help` to list commands and `gkm-msp prepare-release --help` for release options.

| Command | Result |
| --- | --- |
| `gkm-msp convert-yaml-to-json < FILE` | Convert a YAML document on standard input to JSON. |
| `gkm-msp generate-classes FILE` | List exported classes. |
| `gkm-msp generate-schema FILE` | Print the processed schema as YAML. |
| `gkm-msp generate-merged-schema FILE` | Print YAML with imported definitions merged into the source. |
| `gkm-msp generate-split-schemas FILE` | Write a JSON Schema file for each exported class. |
| `gkm-msp generate-rst FILE` | Generate RST definitions and cross-references. |
| `gkm-msp update-schema-versions --check schema/example` | Report stale configured versions without editing sources. |
| `gkm-msp update-schema-versions schema/example` | Update managed version segments in source IDs and references. |

The build writes local classes under `json/` and `def/`. A profile such as
`trial-profile-source.yaml` writes its own classes under `json/trial/` and
`def/trial/`. Top-level `def/` also contains imported classes and references
from sibling sources. See the [worked example](docs/example-workflow/index.md)
for a build you can run in a temporary directory.

### Migrating to the unified CLI

This release removes the standalone commands and their Python modules.
Reinstall the package, then replace command names in Makefiles, shell
scripts, and CI jobs. Keep the same source paths and output redirections.

| Existing command | New command |
| --- | --- |
| `jsy2js` | `gkm-msp convert-yaml-to-json` |
| `source2jsy` | `gkm-msp generate-schema` |
| `source2mergedjsy` | `gkm-msp generate-merged-schema` |
| `source2splitjs` | `gkm-msp generate-split-schemas` |
| `source2classes` | `gkm-msp generate-classes` |
| `y2t` | `gkm-msp generate-rst` |

If you tested the release tooling before this change, replace
`source2updated` with `gkm-msp update-schema-versions` and `gkm-release-prep`
with `gkm-msp prepare-release`.

For Python imports under `ga4gh.gkm.metaschema`, replace `tools.source_proc`
with `tools.schema_processor`. Each script module now matches its subcommand
with underscores in place of hyphens. For example, use
`scripts.generate_split_schemas.write_split_schemas` in place of
`scripts.source2splitjs.split_defs_to_js` and
`scripts.generate_rst.flatten_all_of` in place of `scripts.y2t.flatten_allof`.

<details>
<summary>Renamed YamlSchemaProcessor methods</summary>

| Previous method | Replacement |
| --- | --- |
| `build_inheritance_dicts` | `build_inheritance_maps` |
| `merge_imported` | `merge_imported_schemas` |
| `js_json_dump` | `write_schema_json` |
| `js_yaml_dump` | `write_schema_yaml` |
| `clean_for_js` | `remove_source_only_annotations` |
| `process_property_tree_refs` | `process_property_references` |
| `get_class_abs_path` | `get_absolute_class_path` |
| `concretize_class_ref` | `concretize_class_reference` |
| `class_is_subclass` | `is_subclass` |
| `class_is_abstract` | `is_abstract_class` |
| `class_is_container` | `is_container_class` |
| `class_is_protected` | `is_protected_class` |
| `class_is_ga4gh_identifiable` | `is_ga4gh_identifiable_class` |
| `class_is_passthrough` | `is_passthrough_class` |
| `class_is_primitive` | `is_primitive_class` |

</details>

### Preparing a release

Use a trusted checkout. The release command runs the product’s Makefiles.
For a product without an upstream submodule, validate locally, prepare the
release, and inspect the changes.

```sh
gkm-msp prepare-release --version 1.1.0 --validate --fail-on-dirty
gkm-msp prepare-release --version 1.1.0 --fail-on-dirty
git status --short
git diff
```

For a downstream product, select the upstream branch, use the currently
configured branch, or explicitly skip the upstream update. The
[release guide](docs/release-management/release-prep.md) covers tag selection
and recovery after a partial build. Changes remain unstaged for review.

### Building a product’s Sphinx documentation

Product repositories that use Sphinx typically keep hand-written RST in
`docs/source/`. Include the generated definitions there and define the
[`maturity-model` substitution](METASCHEMA_BEHAVIOR.md#8-outputs) in `conf.py`.

If the product provides a `watch` target, install [entr](https://eradman.com/entrproject/)
with `brew install entr` on macOS. Run `make clean watch` from the product’s
`docs/` directory and open `docs/build/html/index.html`. Run a clean build
after removing or renaming classes.
