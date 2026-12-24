# Release Preparation

Use `gkm-msp prepare-release` to update the product version, rebuild its artifacts,
and check the generated changes before committing a release.

## Before you start

Use a trusted checkout. The command runs the repository’s Makefiles and may
fetch the configured upstream repository. Review the Makefiles, submodule
URL, and working tree first. Keep credentials out of Git URLs, configuration,
and command arguments. Use your Git credential helper for private repositories.

Run a local preflight from a clean checkout. For a product with one upstream
dependency, this example uses the branch recorded in `.gitmodules`.

```shell
git status --short
gkm-msp prepare-release --version 1.1.0 --use-current-upstream-branch --validate --fail-on-dirty
```

Validation checks the local product, version input, checkout, and available
refs. It skips fetching, rewriting sources, and running the build. A release
can still fail during those later steps.

Run this command from the root of the product repository being released. The
repository root must contain `schema/`. The product name is inferred from the
repository directory name. For example, a checkout named `va-spec`
uses `schema/va-spec/metaschema.yaml`.

## What It Changes

The command updates the immediate upstream submodule when needed, updates the
local product version, regenerates artifacts, and verifies source references.
It does not stage files, commit, tag, or push changes. Review the working tree
diff and create the release commit manually.

If a later step fails, release prep does not roll back earlier changes to
`.gitmodules`, the submodule checkout, source YAML, or generated artifacts.
Review and resolve the resulting working tree changes manually.

Release prep warns if the product repo or upstream submodule has uncommitted
changes. Use `--fail-on-dirty` when those warnings should fail the command.

## Downstream Products

For downstream products, the immediate upstream product is inferred from the
single submodule entry in `.gitmodules`. Release prep intentionally accepts only
one immediate upstream submodule. Transitive upstream products should be updated
in their own release branches first.

### Change the Upstream Branch

Provide `--upstream-branch` when the upstream branch should be changed or
explicitly rewritten:

```shell
gkm-msp prepare-release --version 1.1.0 --upstream-branch 1.2.0-ballot.2026-07
```

### Keep the Current Upstream Branch

If the existing `.gitmodules` branch is already correct, provide
`--use-current-upstream-branch` instead:

```shell
gkm-msp prepare-release --version 1.1.0 --use-current-upstream-branch
```

### Release Workflow

Choose a local check or a release run. Only the release run changes the working tree.

```mermaid
flowchart TD
  Start[gkm-msp prepare-release] --> Check{Validation only?}
  Check -->|Yes| Local[Check local inputs and refs]
  Local --> Stop[Report plan without writing]
  Check -->|No| Upstream{Update upstream?}
  Upstream -->|Yes| Tag[Fetch and resolve a reachable tag]
  Tag --> Checkout[Check out tag and record branch]
  Checkout --> Config[Update metaschema.yaml]
  Upstream -->|No| Config
  Config --> Sources[Update source versions]
  Sources --> Build[Run make clean and make all]
  Build --> Verify[Check managed references]
  Verify --> Review[Review unstaged changes]
```

For a downstream release with an upstream update, the steps are as follows.

1. Initialize the submodule if needed, then fetch remote branches and tags.
2. Verify `origin/<branch>` and resolve the requested or highest reachable semantic version tag.
3. Check out the resolved tag with a detached HEAD. Record a new tracking
   branch in `.gitmodules` if requested.
4. Update the local product version and source YAML version references.
5. Run `make clean`, then `make all` to regenerate artifacts.
6. Verify source YAML references with `gkm-msp update-schema-versions --check`.

### Pin an Upstream Tag

To pin a specific upstream tag instead of using the highest reachable semantic version tag, pass
`--upstream-tag`:

```shell
gkm-msp prepare-release --version 1.1.0 --upstream-branch 1.2.0-ballot.2026-07 --upstream-tag v1.2.0-ballot.2026-07.1
```

`--upstream-tag` expects the exact Git tag name, including `v` when present.
The tag selects the Git checkout. Versions in `metaschema.yaml` omit `v`.

If the current `.gitmodules` branch is correct and only the tag should be
pinned, combine the tag with `--use-current-upstream-branch`.

### Keep the Existing Submodule Checkout

If the imported product is already at the correct checkout and should not be
updated, use `--skip-upstream`:

```shell
gkm-msp prepare-release --version 1.1.0 --skip-upstream
```

This leaves `.gitmodules` and the submodule checkout unchanged. The command
still updates the local product version, regenerates artifacts, and verifies
source YAML references.

## First Product

The first product in the release chain, such as `gkm-core`, has no upstream
submodule. For those products, omit the upstream flags:

```shell
gkm-msp prepare-release --version 1.2.0
```

If `.gitmodules` is missing but a `schema/submodules` directory exists, release prep
fails because the checkout looks like a downstream product with incomplete
submodule metadata.

## Validation

To validate the product config, `.gitmodules` entry, submodule directory,
branch, and resolved tag without changing files, add `--validate`:

```shell
gkm-msp prepare-release --validate --version 1.1.0 --upstream-branch 1.2.0-ballot.2026-07
```

The command prints the product, schema path, submodule branch/tag, and build
steps as it runs.

Validation checks the local git state only. It does not initialize submodules,
fetch tags, update remote branches, or change files.
