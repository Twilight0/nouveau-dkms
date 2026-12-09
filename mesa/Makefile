VERSION ?= 26.3.1
TARBALL  = mesa-$(VERSION).tar.xz
URL      = https://archive.mesa3d.org/$(TARBALL)
SHA256  ?= 4e4e438eac7b840a9383988cbb7c08dad8041da544b9319fc26d319fa7348961

UPSTREAM = upstream
SRC      = build/mesa-$(VERSION)
BUILD    = build/build-$(VERSION)

# Mirrored in PKGBUILD. iris/intel are kept so a hybrid laptop retains iGPU
# acceleration when this package replaces the distro Mesa.
MESON_FLAGS ?= \
	--buildtype=release \
	-Dplatforms=x11,wayland \
	-Dgallium-drivers=nouveau,iris,zink,llvmpipe \
	-Dvulkan-drivers=nouveau,intel \
	-Dglx=dri \
	-Degl=enabled \
	-Dgles2=enabled \
	-Dgles1=disabled \
	-Dllvmpipe=enabled \
	-Dllvm=enabled \
	-Dshared-glapi=enabled

all: help

help:
	@echo "mesa-aliveos $(VERSION) — pinned Mesa with a modular patch queue"
	@echo
	@echo "  make fetch       - download $(TARBALL) and verify its sha256"
	@echo "  make src-prep    - extract and apply patches/series (--fuzz=0)"
	@echo "  make check       - fetch + src-prep; fails on any patch conflict"
	@echo "  make build       - meson setup + ninja"
	@echo "  make clean       - remove build/"
	@echo "  make distclean   - remove build/ and upstream/"
	@echo "  make print-srcinfo - regenerate .SRCINFO from PKGBUILD"

fetch:
	@mkdir -p $(UPSTREAM)
	@test -f $(UPSTREAM)/$(TARBALL) || \
		curl -fL --retry 3 -o $(UPSTREAM)/$(TARBALL) $(URL)
	@echo "$(SHA256)  $(UPSTREAM)/$(TARBALL)" | sha256sum -c -

src-prep: fetch
	@rm -rf $(SRC) $(BUILD)
	@mkdir -p build
	@tar -xf $(UPSTREAM)/$(TARBALL) -C build
	@set -e; \
	if [ -s patches/series ]; then \
		while IFS= read -r line; do \
			p=$$(printf '%s\n' "$$line" | sed 's/#.*//' | tr -d '[:space:]'); \
			[ -z "$$p" ] && continue; \
			[ -f "patches/$$p" ] || { echo "missing patches/$$p" >&2; exit 1; }; \
			echo "  [patch] $$p"; \
			patch --fuzz=0 -Np1 -d "$(SRC)" < "patches/$$p"; \
		done < patches/series; \
	fi
	@echo "[+] $(SRC) ready"

check: src-prep
	@echo "[+] patches/series applied cleanly with --fuzz=0"

build: src-prep
	meson setup $(BUILD) $(SRC) --prefix=/usr $(MESON_FLAGS)
	ninja -C $(BUILD)

print-srcinfo:
	makepkg --printsrcinfo > .SRCINFO

clean:
	rm -rf build

distclean: clean
	rm -rf $(UPSTREAM)

.PHONY: all help fetch src-prep check build print-srcinfo clean distclean
