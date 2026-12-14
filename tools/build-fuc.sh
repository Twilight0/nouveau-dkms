#!/usr/bin/env bash
# Rebuild a nouveau *.fuc / *.fuc3 / *.fuc5 source into the kernel's
# <name>.fucN.h blob.
#
#   tools/build-fuc.sh <source.fuc5> <output.h> [include-dir ...]
#
# envytools' current frontend (envyas) has no preprocessor, and the nouveau
# sources use the historical '/*\n*/' line-join trick.  tools/fuc-preproc.py
# handles #define/#include/#if and turns the join points back into instruction
# separators; envyas then assembles one instruction per line.
#
# Point ENVYAS at an envyas binary, or build envytools under scratch/envytools.
# The result is byte-identical to the upstream .h files (verified for
# hubgm107, gpcgm107, hubgk208 and gpcgk208).

set -euo pipefail

src=${1:?usage: build-fuc.sh <source.fucN> <output.h> [incdir ...]}
out=${2:?usage: build-fuc.sh <source.fucN> <output.h> [incdir ...]}
shift 2 || true

root=$(cd "$(dirname "$0")/.." && pwd)
envyas=${ENVYAS:-$root/scratch/envytools/build/envydis/envyas}
preproc=$root/tools/fuc-preproc.py

[ -x "$envyas" ] || {
	echo "missing $envyas (build scratch/envytools first)" >&2
	exit 1
}

case "$src" in
*.fuc0) isa=fuc0 ;;
*.fuc3) isa=fuc3 ;;
*.fuc4) isa=fuc4 ;;
*.fuc5) isa=fuc5 ;;
*.fuc6) isa=fuc6 ;;
*)
	echo "cannot infer falcon version from $src" >&2
	exit 1
	;;
esac

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

python3 "$preproc" "$src" "$@" > "$tmp/fw.fuc"
"$envyas" -m fuc -V "$isa" -a -w -o "$tmp/fw.h" < "$tmp/fw.fuc"

{
	echo "/* SPDX-License-Identifier: MIT */"
	sed -e 's/^uint32_t /static uint32_t /' "$tmp/fw.h"
} > "$out"

echo "wrote $out ($(grep -c '^	0x' "$out") words)"
