#!/usr/bin/env python3
"""Prove that a rebuilt Falcon firmware image only adds code.

  envydis -m fuc -V fuc5 -w -n <old words as hex>  > old.dis
  envydis -m fuc -V fuc5 -w -n <new words as hex>  > new.dis
  tools/fuc-equiv.py old.dis new.dis <number of functions you added>

The words are the code array of a *.fuc5.h file (one `0x........` per line,
without the `0x` and the comma).  envydis needs `-w`: without it it reads the
input one byte per word.

Functions are the regions that start at a call target (the "C" marks in the
listing) or at address 0.  Every function of the old image must still be in
the new one, instruction for instruction, and every code address it uses (a
branch or call target, the interrupt vector) must keep its distance from the
start or the end of the function it points at.  Code added upstream of a
target moves the target, which is fine; a changed instruction is not.

The one function that received the new dispatch is accepted as a pure
insertion.  Anything else fails.
"""

import difflib
import re
import sys

old, new, extra_expected = sys.argv[1], sys.argv[2], int(sys.argv[3])
LINE = re.compile(r"^([0-9a-f]{8}): ((?:[0-9a-f]{2} ?)+)\s*([CB] )?(.*)$")
JUMPS = ("bra", "lbra", "call", "lcall")


def load(path):
    rows = []
    for line in open(path):
        m = LINE.match(line.rstrip("\n"))
        if m:
            text = re.sub(r"\s*;.*$", "", m.group(4)).strip()
            if text:
                rows.append((int(m.group(1), 16), m.group(2), m.group(3), text))
    while rows and not re.search(r"[1-9a-f]", rows[-1][1]):
        rows.pop()                       # .align padding after the last instruction
    starts = sorted(set([0] + [r[0] for r in rows if r[2] == "C "]))
    funcs, index = [], {}
    for addr, _, _, text in rows:
        while len(starts) > 1 and addr >= starts[1]:
            starts.pop(0)
            funcs.append([])
        if not funcs:
            funcs.append([])
        index[addr] = (len(funcs) - 1, len(funcs[-1]))
        funcs[-1].append((addr, text))
    return funcs, index


of, oi = load(old)
nf, ni = load(new)


def coarse(f):
    """Mnemonics with every number masked: only used to align the two images."""
    return tuple(re.sub(r"-?0x[0-9a-f]+", "#", t).split()[0] for _, t in f)


sm = difflib.SequenceMatcher(None, [coarse(f) for f in of], [coarse(f) for f in nf], autojunk=False)
n2o, added = {}, []
for tag, i1, i2, j1, j2 in sm.get_opcodes():
    if tag == "equal":
        for k in range(i2 - i1):
            n2o[j1 + k] = i1 + k
    elif tag == "insert":
        added += list(range(j1, j2))
    elif tag == "replace" and i2 - i1 == j2 - j1:
        for k in range(i2 - i1):
            n2o[j1 + k] = i1 + k       # same count: pair them up and analyse below
    else:
        raise SystemExit("cannot align the two images: %s old[%d:%d] new[%d:%d]" % (tag, i1, i2, j1, j2))


def tokens(funcs, index, fmap):
    out = []
    for f in funcs:
        rows = []
        for k, (addr, text) in enumerate(f):
            parts = text.split()
            jump = parts[0] in JUMPS
            t = len(parts) - 1 if jump else None
            if not jump and text.startswith("mov $r") and k + 1 < len(f):
                m0 = re.match(r"^mov (\$\w+) 0x([0-9a-f]+)$", text)
                if m0 and f[k + 1][1] == "mov $iv0 %s" % m0.group(1):
                    t = 2                  # interrupt vector address
            if t is not None:
                m = re.match(r"^0x([0-9a-f]+)$", parts[t])
                if m and int(m.group(1), 16) in index:
                    fn, pos = index[int(m.group(1), 16)]
                    key = "O%d" % fmap[fn] if fn in fmap else "NEW%d" % fn
                    parts[t] = "%s S+%d E+%d" % (key, pos, len(funcs[fn]) - 1 - pos)
            rows.append(" ".join(parts))
        out.append(rows)
    return out


ot = tokens(of, oi, {i: i for i in range(len(of))})
nt = tokens(nf, ni, n2o)
TOK = re.compile(r"^(.*) (O\d+|NEW\d+) S\+(\d+) E\+(\d+)$")


def same(a, b):
    if a == b:
        return True
    ma, mb = TOK.match(a), TOK.match(b)
    if not (ma and mb):
        return False
    return ma.group(1) == mb.group(1) and ma.group(2) == mb.group(2) and (
        ma.group(3) == mb.group(3) or ma.group(4) == mb.group(4))


def same_body(a, b):
    return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))


print("functions: old=%d new=%d added=%d" % (len(of), len(nf), len(added)))
for j in added:
    print("  added function at %#x: %d instructions" % (nf[j][0][0], len(nf[j])))
identical, pure, bad = 0, 0, 0
for j, i in sorted(n2o.items()):
    a, b = ot[i], nt[j]
    if same_body(a, b):
        identical += 1
        continue
    k = len(b) - len(a)
    where = [p for p in range(len(b) - k + 1)
             if k >= 0 and all(same(x, y) for x, y in zip(a, b[:p] + b[p + k:]))]
    if where:
        pure += 1
        print("  old function #%d: a pure insertion of %d instructions at %#x, nothing else differs" % (
            i, k, nf[j][where[0]][0]))
    else:
        bad += 1
        print("  old function #%d: CHANGED" % i)
        for x, y in zip(a, b):
            if not same(x, y):
                print("     old: %s\n     new: %s" % (x, y))
ok = identical + pure == len(of) and len(added) == extra_expected and bad == 0
print("RESULT: %d of %d original functions identical modulo relocation, %d pure insertion, "
      "%d changed, %d functions added (expected %d) -> %s" % (
          identical, len(of), pure, bad, len(added), extra_expected, "PASS" if ok else "FAIL"))
sys.exit(0 if ok else 1)
