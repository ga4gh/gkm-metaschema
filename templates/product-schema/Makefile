.PHONY: all clean
all:
	@set -e; for dir in build json def; do \
	  if [ -L "$$dir" ]; then echo "Linked output directory: $$dir" >&2; exit 1; fi; \
	done
	source2updated --disallow-versioned-refs .
	mkdir -p build
	@set -e; for source in ./*-source.yaml; do \
	  stem=$${source%-source.yaml}; \
	  source2classes "$$source" > "build/$$stem.classes"; \
	  source2splitjs "$$source"; \
	  y2t "$$source"; \
	done
	$(MAKE) -f prune.mk prune

# Profiles own nested directories under json/ and def/. Reserve all three
# output directories for generated files, including shared RST definitions.
clean:
	rm -rf build json def
