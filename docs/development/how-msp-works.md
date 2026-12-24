# Processor Internals

This guide is for contributors who need to understand MSP's processing model.
Schema-authoring and release rules are documented in [How It Works](../schema-authoring/index.md)
and [Release Preparation](../release-management/release-prep.md).

## Processing Model

```mermaid
flowchart LR
  Config[Optional metaschema.yaml] -.-> Processor[YamlSchemaProcessor]
  Source[Root source YAML] --> Processor
  Imports[Imported source YAML] --> Processor
  Processor --> Resolved[Resolved schema model]
  Resolved --> Merged[Merged YAML]
  Resolved --> Json[Split JSON Schema]
  Resolved --> Rst[RST definitions]
```

`YamlSchemaProcessor` loads a root source YAML file and, when present, its product
`metaschema.yaml`. It applies local configuration, loads imports when their
definitions are needed, and resolves inheritance and references into a
processed schema model.

## Configuration Boundaries

Each product owns one `metaschema.yaml` at `schema/<product>/`. That file owns
the local product version and the imports and namespaces used directly by the
product. Imported products own their own versions. MSP reads them from each imported product’s configuration.

Source YAML provides local model definitions. Generated artifacts contain the
complete inherited definitions and concrete references.

## Output Paths

The source-processing scripts use the processed model to produce output:

* `gkm-msp generate-split-schemas` writes one JSON Schema artifact per exported class.
* `gkm-msp generate-rst` writes RST definition artifacts.
* `gkm-msp generate-classes` writes the class list used by product builds.

Generated output must use concrete `$ref` URLs and versions. It must not retain
`$refCurie` or `{version}` templates.

## Where to make changes

| Responsibility | Module under `src/ga4gh/gkm/metaschema/` |
| --- | --- |
| Discover config and apply referenced imports | `tools/product_config.py`, `tools/schema_config.py` |
| Resolve inheritance and combine property constraints | `tools/schema_processor.py`, `tools/schema_properties.py` |
| Route split references and render folder-wide RST | `scripts/generate_split_schemas.py`, `scripts/generate_rst.py` |
| Plan source edits and replace files | `tools/release_prep/update_schema_versions.py`, `tools/release_prep/file_operations.py` |
| Select upstream tags and coordinate builds | `tools/release_prep/upstream_repositories.py`, `tools/release_prep/prepare_release.py` |

## Version Management

`gkm-msp update-schema-versions` applies configured versions to source URL segments and checks
for hard-coded versioned references. `gkm-msp prepare-release` coordinates release
updates around that command, the immediate upstream submodule, and the product
build.
