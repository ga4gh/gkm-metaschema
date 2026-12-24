# Overview

This section explains the files and workflow used to develop a GKS product
schema. Source YAML files are hand-edited JSON Schema source documents written
in YAML. They define local model content and relationships. MSP generates the
complete inherited JSON Schema and RST artifacts. Use this guide when editing models and their documentation.

```mermaid
flowchart LR
  Source[Source YAML with local definitions] --> MSP[MSP resolves inheritance and imports]
  Config[Optional product config] -.-> MSP
  MSP --> Json[Split JSON Schema]
  MSP --> Rst[Generated RST]
```

* [Source YAML and Generated Output](source-and-output.md) explains the source
  files, generated artifacts, and expected product layout.
* [Product Build Template](product-build-template.md) shows the reusable
  `Makefile` and `prune.mk` used to generate and maintain artifacts.
* [Configuration](configuration.md) explains the product-level version, import,
  and namespace configuration.
* [References to Other Models](references.md) explains how to use `$refCurie`
  values instead of hard-coded versioned references.
* [Build and Review](build-and-review.md) explains how to generate and inspect
  artifacts.
* [Frequently Asked Questions](frequently-asked-questions.md) answers common
  questions about source files, versions, and dependencies.
