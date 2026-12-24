# Build and review

Run a read-only check from the repository root. Replace `example` with your
product directory.

```shell
gkm-msp update-schema-versions --check --disallow-versioned-refs schema/example
```

The command scans `*-source.yaml` files recursively. It reports stale `$id`
and `$ref` values with file and line numbers. Strict mode flags references to
managed products written as versioned URLs. Replace those with `$refCurie`.
Expand YAML aliases before checking sources so an edit cannot affect another
field through a shared anchor.

To update configured version segments and rebuild with the product templates,
run these commands in a trusted checkout.

```shell
gkm-msp update-schema-versions --disallow-versioned-refs schema/example
make -C schema all
git status --short
git diff -- schema
```

Check that descriptions and comments stayed intact, that generated references
have the expected product versions, and that the JSON contains no unresolved
`$refCurie` or `{version}` placeholders. Review new files as well as the diff.
The template’s `clean` target deletes the generated `build/`, `json/`, and
`def/` directories. Keep hand-written files outside those directories.
