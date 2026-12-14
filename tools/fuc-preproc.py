#!/usr/bin/env python3
"""Minimal preprocessor for nouveau *.fuc sources.

The nouveau fuc sources rely on the historical envytools 'fuc' frontend:
  * '#define ... /*\n*/ instruction' joins the definition into one logical
    line, but the join points are instruction boundaries.  We remember them
    as \x01 and turn them back into real newlines when the macro is expanded.
  * one instruction per line for the assembler (envyas does not accept
    free-form instruction lists).

Directives used by the current tree: #define #undef #include #ifdef #ifndef
#if #else #endif.  Enough to rebuild hubgm107.fuc5 / gpcgm107.fuc5.
"""

import os
import re
import sys

MARK = "\x01"
IDENT = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")


class Preproc:
    def __init__(self, incdirs):
        self.macros = {}  # name -> (params|None, body)
        self.incdirs = incdirs

    # ---------------------------------------------------------------- comments
    def strip_comments(self, text):
        out = []
        i, n = 0, len(text)
        at_start = True
        in_define = False
        while i < n:
            if at_start:
                m = re.match(r"[ \t]*#[ \t]*([A-Za-z_]+)", text[i:])
                if m and m.group(1) == "define":
                    in_define = True
            c = text[i]
            if text.startswith("/*", i):
                j = text.find("*/", i + 2)
                if j < 0:
                    j = n - 2
                nl = text.count("\n", i, j + 2)
                if in_define:
                    out.append(MARK * nl if nl else " ")
                else:
                    out.append("\n" * nl)
                i = j + 2
                continue
            if text.startswith("//", i):
                j = text.find("\n", i)
                if j < 0:
                    j = n
                i = j
                continue
            out.append(c)
            if c == "\n":
                at_start = True
                in_define = False
            elif c not in " \t":
                at_start = False
            i += 1
        return "".join(out)

    # ------------------------------------------------------------- expression
    def eval_if(self, expr, where):
        # 'defined(NAME)' / 'defined NAME' are resolved before macro expansion.
        expr = re.sub(r"defined\s*\(\s*([A-Za-z_][A-Za-z_0-9]*)\s*\)",
                      lambda m: " 1 " if m.group(1) in self.macros else " 0 ",
                      expr)
        expr = re.sub(r"defined\s+([A-Za-z_][A-Za-z_0-9]*)",
                      lambda m: " 1 " if m.group(1) in self.macros else " 0 ",
                      expr)
        expr = self.expand(expr)

        def num(m):
            return str(int(m.group(0), 0))
        expr = re.sub(r"\b0[xX][0-9a-fA-F]+\b|\b[0-9]+\b", num, expr)

        def repl(m):
            return " 0 "
        expr = IDENT.sub(repl, expr)
        expr = expr.replace("&&", " and ").replace("||", " or ")
        expr = re.sub(r"!(?!=)", " not ", expr)
        if not re.fullmatch(r"[0-9a-fA-FxX +\-*/%()<>=!&|^~a-z]*", expr):
            raise SystemExit("bad #if expression %r at %s" % (expr, where))
        try:
            return bool(eval(expr, {"__builtins__": {}}, {}))
        except Exception as e:
            raise SystemExit("cannot evaluate #if %r at %s: %s" % (expr, where, e))

    # ----------------------------------------------------------- macro expand
    def expand(self, text, active=frozenset()):
        out = []
        i, n = 0, len(text)
        while i < n:
            m = IDENT.match(text, i)
            if not m:
                out.append(text[i])
                i += 1
                continue
            name = m.group(0)
            i = m.end()
            if name not in self.macros or name in active:
                out.append(name)
                continue
            params, body = self.macros[name]
            if params is None:
                out.append(self.expand(body.replace(MARK, "\n"), active | {name}))
                continue
            j = i
            while j < n and text[j] in " \t\n":
                j += 1
            if j >= n or text[j] != "(":
                out.append(name)
                continue
            depth, k, args, cur = 0, j, [], []
            while k < n:
                ch = text[k]
                if ch == "(":
                    depth += 1
                    if depth > 1:
                        cur.append(ch)
                elif ch == ")":
                    depth -= 1
                    if depth == 0:
                        break
                    cur.append(ch)
                elif ch == "," and depth == 1:
                    args.append("".join(cur))
                    cur = []
                else:
                    cur.append(ch)
                k += 1
            args.append("".join(cur))
            i = k + 1
            if len(params) == 0 and args == [""]:
                args = []
            if len(args) != len(params):
                raise SystemExit("%s expects %d args, got %d" % (name, len(params), len(args)))
            sub = body
            for p, a in zip(params, args):
                sub = re.sub(r"\b%s\b" % re.escape(p), lambda _m, a=a: a, sub)
            sub = re.sub(r"\s*##\s*", "", sub)
            out.append(self.expand(sub.replace(MARK, "\n"), active | {name}))
        return "".join(out)

    # ------------------------------------------------------------------ parse
    def run(self, path):
        with open(path, "r") as f:
            raw = f.read()
        text = self.strip_comments(raw)
        out = []
        stack = []
        active = True
        for lineno, line in enumerate(text.split("\n"), 1):
            where = "%s:%d" % (path, lineno)
            m = re.match(r"[ \t]*#[ \t]*([A-Za-z_]+)[ \t]*(.*)$", line)
            if not m:
                out.append(self.expand(line) if active else "")
                continue
            d, arg = m.group(1), m.group(2).strip()
            if d in ("if", "ifdef", "ifndef"):
                if not active:
                    stack.append((active, False))
                    continue
                if d == "if":
                    cond = self.eval_if(arg, where)
                elif d == "ifdef":
                    cond = arg.split()[0] in self.macros
                else:
                    cond = arg.split()[0] not in self.macros
                stack.append((active, cond))
                active = cond
            elif d == "else":
                if not stack:
                    raise SystemExit("#else without #if at %s" % where)
                parent, cond = stack.pop()
                stack.append((parent, not cond))
                active = parent and not cond
            elif d == "endif":
                if not stack:
                    raise SystemExit("#endif without #if at %s" % where)
                parent, _ = stack.pop()
                active = parent
            elif not active:
                continue
            elif d == "define":
                mm = re.match(r"([A-Za-z_][A-Za-z_0-9]*)(\(([^)]*)\))?[ \t]*(.*)$", arg)
                if not mm:
                    raise SystemExit("bad #define at %s" % where)
                name = mm.group(1)
                params = None
                if mm.group(2) is not None:
                    p = mm.group(3).strip()
                    params = [x.strip() for x in p.split(",")] if p else []
                self.macros[name] = (params, mm.group(4))
            elif d == "undef":
                self.macros.pop(arg.split()[0], None)
            elif d == "include":
                mm = re.match(r'"([^"]+)"', arg)
                if not mm:
                    raise SystemExit("bad #include at %s" % where)
                inc = mm.group(1)
                for base in [os.path.dirname(path)] + self.incdirs:
                    p = os.path.join(base, inc)
                    if os.path.exists(p):
                        out.append(self.run(p))
                        break
                else:
                    raise SystemExit("cannot find include %s from %s" % (inc, where))
            else:
                raise SystemExit("unsupported directive #%s at %s" % (d, where))
        if stack:
            raise SystemExit("unterminated #if in %s" % path)
        return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("usage: fuc-preproc.py <file.fuc> [+incdir ...]")
    pp = Preproc(sys.argv[2:])
    sys.stdout.write(pp.run(sys.argv[1]))
