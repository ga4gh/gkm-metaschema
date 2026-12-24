.PHONY: all clean
all:
	@set -e; for dir in build json def; do \
	  if [ -L "$$dir" ]; then echo "Linked output directory: $$dir" >&2; exit 1; fi; \
	done
	gkm-msp update-schema-versions --disallow-versioned-refs .
	mkdir -p build
	@set -e; for source in ./*-source.yaml; do \
	  stem=$${source%-source.yaml}; \
	  gkm-msp generate-classes "$$source" > "build/$$stem.classes"; \
	  gkm-msp generate-split-schemas "$$source"; \
	  gkm-msp generate-rst "$$source"; \
	done
	$(MAKE) -f prune.mk prune

# Profiles own nested directories under json/ and def/. Reserve all three
# output directories for generated files, including shared RST definitions.
clean:
	rm -rf build json def
