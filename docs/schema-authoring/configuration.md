# Configuration

Existing sources can keep their own imports and namespaces until the product
adopts version management. The update and release commands require a config.

`metaschema.yaml` contains the configuration shared by every source YAML file
in a product. It has three top-level keys:

* `versions` identifies the local product version.
* `imports` maps an alias to the source YAML file that provides an upstream
  model.
* `namespaces` maps an alias to the generated JSON Schema Uniform Resource
  Locator (URL) it represents.

Version values are used in schema URLs. Use `1.1.0`, not a Git tag such as
`v1.1.0`.

For example, a VA-Spec product that uses VRS and Cat-VRS might have this
configuration:

```yaml
versions:
  va-spec: 1.1.0
imports:
  vrs: ../vrs/vrs-source.yaml
  cat-vrs: ../cat-vrs/cat-vrs-source.yaml
namespaces:
  vrs: /ga4gh/schema/vrs/{version}/json/
  cat-vrs: /ga4gh/schema/cat-vrs/{version}/json/
```

For example, if the VRS config sets `vrs: 2.2.0`, a source property with
`$refCurie: vrs:Variation` resolves to `/ga4gh/schema/vrs/2.2.0/json/Variation`.
The VA-Spec product retains its own version, `1.1.0`.

## Ownership

```mermaid
flowchart LR
  Current[Current product metaschema.yaml] --> LocalVersion[Local product version]
  Current --> LocalAliases[Imports and namespaces used by this product]
  Current --> Imported[Imported upstream product]
  Imported --> UpstreamVersion[Upstream product version]
```

Each product owns one `metaschema.yaml`, its local version, and the aliases its
source YAML uses directly. An imported product owns its version. Do not repeat
upstream version values in the downstream product.

When migrating, move `versions`, `imports`, and `namespaces` into the product
config. Adjust relative paths to start at the config directory. Remove the old
sections from each source after verifying that the config covers them. MSP
warns and ignores local copies. The updater reports them and stops before writing.

## Imports and Namespaces

Use `imports` when MSP needs an upstream definition, such as for inherited
classes or imported definitions. Use `namespaces` when an alias must render to a
generated `$ref` URL. For split JSON, declare both entries so MSP can find the class owner.
Use the same alias for both entries and in the source CURIE.

Declare only the aliases used directly by the current product's source YAML.
Aliases used by an upstream product are not inherited automatically.

Namespaces can use `{version}`. MSP resolves it from the local product version
or the imported product's `metaschema.yaml`. A namespace with a concrete version
must already match that configured version.

Keep the product's `$id` version concrete and aligned with the local version in
`metaschema.yaml`. MSP reports an error when they do not match.
