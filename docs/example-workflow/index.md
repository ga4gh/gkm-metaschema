# Overview

This workflow develops and releases two products: `foundation-product` and
`dependent-product`. `dependent-product` imports a model from
`foundation-product`. The names describe their relationship. The same ownership
and release sequence applies to GKS products.

1. [Foundation Product](foundation-product.md): define a local model, generate
   artifacts, and prepare its release.
2. [Dependent Product](dependent-product.md): add the foundation product as a
   submodule, reference its model, generate artifacts, and prepare a release
   against a selected foundation branch or tag.

## Try the builds locally

From an MSP checkout with the package installed, copy the examples and build
templates into a scratch directory. Both products sit side by side here so
the imported class resolves without a remote checkout.

```shell
work=$(mktemp -d)
mkdir "$work/schema"
cp -R examples/foundation-product examples/dependent-product "$work/schema/"
cp templates/product-schema/schema/Makefile "$work/schema/"
for product in foundation-product dependent-product; do
  cp templates/product-schema/Makefile templates/product-schema/prune.mk "$work/schema/$product/"
done
make -C "$work/schema" all
cat "$work/schema/dependent-product/json/DependentModel"
```

Look for `/ga4gh/schema/foundation-product/1.0.0/json/FoundationModel` in
the dependent model. The release examples below assume separate Git repositories
with the upstream submodule checked out.
