# Build local sources only. Imported products keep their own release outputs.
# Directory names stay in the shell so Make never evaluates them as commands.
.PHONY: all clean
all clean:
	@set -e; find . -type f -name '*-source.yaml' ! -path '*/import/*' ! -path '*/submodules/*' \
	  -exec dirname {} \; | sort -u | while IFS= read -r dir; do \
	    $(MAKE) -C "$$dir" $@ || exit 1; \
	  done
