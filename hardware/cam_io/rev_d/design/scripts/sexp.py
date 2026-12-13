"""Minimal KiCad S-expression parser / writer.

Atoms are kept as Python objects:
  - Sym(str)  : bare symbol (e.g. at, yes, F.Cu)
  - str       : quoted string
  - int/float : numbers
Lists are Python lists.
"""
import re


class Sym(str):
    """Unquoted atom."""
    pass


_tok = re.compile(r'\s*(?:(\()|(\))|("(?:[^"\\]|\\.)*")|([^\s()"]+))', re.S)


def parse(text):
    pos = 0
    stack = [[]]
    n = len(text)
    while pos < n:
        m = _tok.match(text, pos)
        if not m:
            if text[pos:].strip() == "":
                break
            raise ValueError("parse error at %d: %r" % (pos, text[pos:pos + 40]))
        pos = m.end()
        lp, rp, qs, atom = m.groups()
        if lp:
            stack.append([])
        elif rp:
            lst = stack.pop()
            stack[-1].append(lst)
        elif qs is not None:
            s = qs[1:-1]
            s = s.replace('\\"', '"').replace('\\n', '\n').replace('\\\\', '\\')
            stack[-1].append(s)
        elif atom is not None:
            stack[-1].append(_atom(atom))
    assert len(stack) == 1
    return stack[0][0] if len(stack[0]) == 1 else stack[0]


def _atom(a):
    if re.fullmatch(r'-?\d+', a):
        return int(a)
    if re.fullmatch(r'-?\d*\.\d+(e-?\d+)?|-?\d+\.\d*', a):
        return float(a)
    return Sym(a)


def _fmt_num(v):
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, int):
        return str(v)
    s = ("%.6f" % v).rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    return s


def _q(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n') + '"'


def dumps(node, indent=0):
    """KiCad-like formatting: nested lists on new lines, tab indentation."""
    if not isinstance(node, list):
        if isinstance(node, Sym):
            return str(node)
        if isinstance(node, str):
            return _q(node)
        return _fmt_num(node)
    if not node:
        return "()"
    head = dumps(node[0])
    simple = all(not isinstance(x, list) for x in node)
    if simple:
        return "(" + " ".join(dumps(x) for x in node) + ")"
    # keep xy/pts lists compact
    out = "(" + head
    for x in node[1:]:
        if isinstance(x, list):
            if x and x[0] == "xy" and all(not isinstance(y, list) for y in x):
                out += " " + dumps(x)
            else:
                out += "\n" + "\t" * (indent + 1) + dumps(x, indent + 1)
        else:
            out += " " + dumps(x)
    if any(isinstance(x, list) for x in node[1:]):
        out += "\n" + "\t" * indent + ")"
    else:
        out += ")"
    return out


# ---- helpers -------------------------------------------------------------
def find(node, key):
    """first child list whose head == key"""
    for x in node:
        if isinstance(x, list) and x and x[0] == key:
            return x
    return None


def findall(node, key):
    return [x for x in node if isinstance(x, list) and x and x[0] == key]


def remove(node, key):
    node[:] = [x for x in node if not (isinstance(x, list) and x and x[0] == key)]


def S(*items):
    """build a list; strings starting with ':' become Sym"""
    out = []
    for it in items:
        if isinstance(it, str) and not isinstance(it, Sym) and it.startswith(":"):
            out.append(Sym(it[1:]))
        else:
            out.append(it)
    return out


def load(path):
    with open(path, encoding="utf-8") as f:
        return parse(f.read())


def save(node, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write(dumps(node) + "\n")
