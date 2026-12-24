# Overview

GA4GH (the Global Alliance for Genomics and Health) develops the Genomic
Knowledge Standards (GKS). The GKS Metaschema Processor (MSP) processes
hand-edited JSON Schema source documents written in YAML (YAML Ain't Markup
Language). It resolves inheritance and imports to generate complete JSON Schema
and reStructuredText (RST) artifacts. MSP is used by GKM-Core, VRS, Cat-VRS,
and VA-Spec.

Start with the [foundation product](example-workflow/foundation-product.md) to
build a schema from scratch. If you maintain an existing schema, read the
[processor conventions](https://github.com/ga4gh/gkm-metaschema/blob/main/METASCHEMA_BEHAVIOR.md)
and explore the [processing diagram](msp-explainer.html).

[![Schema processing and optional release steps](assets/msp-explainer-light.png#only-light)](msp-explainer.html)
[![Schema processing and optional release steps](assets/msp-explainer-dark.png#only-dark)](msp-explainer.html)

* [How It Works](schema-authoring/index.md): source YAML structure,
  product-level configuration, generated artifacts, and the standard build
  workflow.
* [Release Management](release-management/index.md): tools and processes that
  keep product versions and immediate upstream dependencies aligned for a
  release.
* [Example Workflow](example-workflow/index.md): develops and releases a
  foundation product and a dependent product together.
* [Development](development/index.md): MSP's internal processing model and
  contributor workflow.
