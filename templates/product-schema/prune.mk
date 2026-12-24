# Base classes share json/. Top-level def/ also contains imported classes from
# the entire folder, so a local class list cannot tell which RST files are stale.
# Use make clean and rebuild to refresh that shared documentation.
.PHONY: prune
prune:
	@set -e; test -d build; test ! -L build; test ! -L def; test ! -L json; \
	: > build/base.list; \
	for src in ./*-source.yaml; do \
	  classes="build/$${src%-source.yaml}.classes"; \
	  test -f "$$classes"; \
	  case "$$src" in \
	    *-profile-source.yaml) ns=$${src%-profile-source.yaml} ;; \
	    *) cat "$$classes" >> build/base.list; continue ;; \
	  esac; \
	  test ! -L "json/$$ns"; test ! -L "def/$$ns"; \
	  for file in "json/$$ns"/* "def/$$ns"/*.rst; do \
	    [ -f "$$file" ] || continue; \
	    name=$${file##*/}; \
	    grep -Fxq -e "$${name%.rst}" "$$classes" || { test $$? -eq 1 && rm "$$file" || exit 1; }; \
	  done; \
	done; \
	for file in json/*; do \
	  [ -f "$$file" ] || continue; \
	  grep -Fxq -e "$${file##*/}" build/base.list || { test $$? -eq 1 && rm "$$file" || exit 1; }; \
	done
