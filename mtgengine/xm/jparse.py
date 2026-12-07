"""A small Java reader, just big enough for XMage card constructors.

XMage writes each card as a Java class whose constructor builds abilities out of reusable
effect / cost / condition / target classes. This module turns that source into a plain tree
(`Node`) so `translate.py` can map XMage's classes onto this engine's own structures.
Anything it can't read becomes `Node("unsupported")` - never a guess.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

TOKEN_RE = re.compile(r"""
    (?P<ws>\s+)|(?P<lc>//[^\n]*)|(?P<bc>/\*.*?\*/)
  | (?P<str>"(?:\\.|[^"\\])*")|(?P<chr>'(?:\\.|[^'\\])')
  | (?P<num>\d+(?:\.\d+)?[LlFfDd]?)
  | (?P<id>[A-Za-z_$][A-Za-z0-9_$]*)
  | (?P<op>->|::|\.\.\.|==|!=|<=|>=|&&|\|\||[-+*/%<>?:!=&|^~.,;(){}\[\]@])
""", re.X | re.S)


@dataclass
class Node:
    kind: str                       # new | call | lit | name | unsupported
    name: str = ""
    args: list = field(default_factory=list)
    chain: list = field(default_factory=list)     # [(method, [args])] applied after the primary
    value: object = None
    comment: str = ""

    def __repr__(self):
        if self.kind == "lit":
            return repr(self.value)
        if self.kind in ("new", "call"):
            s = f"{'new ' if self.kind == 'new' else ''}{self.name}({', '.join(map(repr, self.args))})"
        else:
            s = self.name or self.kind
        for m, a in self.chain:
            s += f".{m}({', '.join(map(repr, a))})"
        return s


UNSUP = Node("unsupported")


def tokenize(src: str):
    out, pos = [], 0
    pending_comment = ""
    while pos < len(src):
        m = TOKEN_RE.match(src, pos)
        if not m:
            pos += 1
            continue
        pos = m.end()
        k = m.lastgroup
        if k == "ws":
            continue
        if k == "lc":
            pending_comment = m.group().lstrip("/ ").strip() or pending_comment
            continue
        if k == "bc":
            continue
        out.append((k, m.group(), pending_comment))
        pending_comment = ""
    return out


class Parser:
    def __init__(self, toks):
        self.t = toks
        self.i = 0

    # ---- helpers
    def peek(self, k=0):
        j = self.i + k
        return self.t[j] if j < len(self.t) else ("eof", "", "")

    def next(self):
        tok = self.peek()
        self.i += 1
        return tok

    def accept(self, text):
        if self.peek()[1] == text and self.peek()[0] in ("op", "id"):
            self.i += 1
            return True
        return False

    def skip_balanced(self, open_, close):
        depth = 0
        while self.i < len(self.t):
            v = self.next()[1]
            if v == open_:
                depth += 1
            elif v == close:
                depth -= 1
                if depth == 0:
                    return

    def skip_generics(self):
        if self.peek()[1] != "<":
            return
        depth = 0
        while self.i < len(self.t):
            v = self.next()[1]
            if v == "<":
                depth += 1
            elif v == ">":
                depth -= 1
                if depth == 0:
                    return
            elif v in (";", "{", "}", "("):
                self.i -= 1
                return

    # ---- expressions
    def args(self):
        out = []
        if not self.accept("("):
            return out
        if self.accept(")"):
            return out
        while True:
            out.append(self.expr())
            if self.accept(","):
                continue
            if self.accept(")"):
                return out
            # unreadable argument: resync to the matching close paren
            depth = 1
            while self.i < len(self.t) and depth:
                v = self.next()[1]
                depth += (v == "(") - (v == ")")
            out.append(UNSUP)
            return out

    def expr(self) -> Node:
        left = self.unary()
        while self.peek()[0] == "op" and self.peek()[1] in ("+", "-", "*", "/", "%", "==", "!=", "<", ">", "<=", ">=",
                                                              "&&", "||", "?", ":", "&", "|"):
            op = self.next()[1]
            right = self.unary()
            if op in "+-*" and left.kind == "lit" and right.kind == "lit" and isinstance(left.value, int) \
                    and isinstance(right.value, int):
                left = Node("lit", value={"+": left.value + right.value, "-": left.value - right.value,
                                          "*": left.value * right.value}[op])
            elif op == "+" and left.kind == "lit" and right.kind == "lit":
                left = Node("lit", value=str(left.value) + str(right.value))
            else:
                left = Node("unsupported", name=f"op{op}")
        return left

    def unary(self) -> Node:
        k, v, c = self.peek()
        if v in ("-", "!", "~") and k == "op":
            self.next()
            n = self.unary()
            if v == "-" and n.kind == "lit" and isinstance(n.value, (int, float)):
                return Node("lit", value=-n.value)
            return Node("unsupported", name="unary")
        return self.postfix(self.primary())

    def primary(self) -> Node:
        k, v, c = self.next()
        if k == "num":
            s = v.rstrip("LlFfDd")
            return Node("lit", value=int(s) if s.isdigit() else float(s), comment=c)
        if k == "str":
            return Node("lit", value=bytes(v[1:-1], "utf-8").decode("unicode_escape", "ignore"), comment=c)
        if k == "chr":
            return Node("lit", value=v[1:-1])
        if v == "(" and k == "op":
            # cast "(Type) expr" or parenthesised expression
            if self.peek()[0] == "id" and self.peek(1)[1] == ")" and self.peek(2)[0] in ("id", "num", "str") \
                    and self.peek()[1][:1].isupper():
                self.i += 2
                return self.unary()
            e = self.expr()
            if not self.accept(")"):
                self.i -= 1
                self.skip_balanced("(", ")") if False else None
                return UNSUP
            return e
        if k == "id":
            if v == "new":
                tk, tv, _ = self.next()
                name = tv
                while self.peek()[1] == "." and self.peek(1)[0] == "id":      # new a.b.C(...)
                    self.next()
                    name = self.next()[1]
                self.skip_generics()
                if self.peek()[1] == "[":
                    self.skip_balanced("[", "]")
                    if self.peek()[1] == "{":
                        self.skip_balanced("{", "}")
                    return Node("unsupported", name="array")
                args = self.args()
                if self.peek()[1] == "{":                      # anonymous class body
                    self.skip_balanced("{", "}")
                    return Node("unsupported", name="anon:" + name)
                return Node("new", name=name, args=args, comment=c)
            if v in ("true", "false"):
                return Node("lit", value=v == "true")
            if v == "null":
                return Node("lit", value=None)
            # lambda "x ->"
            if self.peek()[1] == "->":
                self.next()
                self.swallow_lambda()
                return Node("unsupported", name="lambda")
            if self.peek()[1] == "(":
                return Node("call", name=v, args=self.args(), comment=c)
            return Node("name", name=v, comment=c)
        return UNSUP

    def swallow_lambda(self):
        if self.peek()[1] == "{":
            self.skip_balanced("{", "}")
            return
        depth = 0
        while self.i < len(self.t):
            v = self.peek()[1]
            if v in ("(", "[", "{"):
                depth += 1
            elif v in (")", "]", "}"):
                if depth == 0:
                    return
                depth -= 1
            elif v in (",", ";") and depth == 0:
                return
            self.i += 1

    def postfix(self, n: Node) -> Node:
        while self.peek()[1] == "." and self.peek()[0] == "op":
            self.next()
            self.skip_generics()
            k, name, _ = self.next()
            if k != "id":
                return UNSUP
            if self.peek()[1] == "(":
                n.chain.append((name, self.args()))
            else:
                if n.kind == "name":
                    n.name += "." + name           # Duration.EndOfTurn, CounterType.P1P1
                else:
                    n.chain.append((name, None))
        if self.peek()[1] == "::":
            self.next()
            self.next()
            return UNSUP
        return n


def parse_expr(src: str) -> Node:
    return Parser(tokenize(src)).expr()


# ---------------------------------------------------------------- whole card files
@dataclass
class CardSource:
    cls: str
    super_args: list
    stmts: list                  # list of (kind, ...) tuples, see _stmt
    fields: dict
    base: str = "CardImpl"
    unsupported: int = 0
    static_stmts: list = field(default_factory=list)


def _split_statements(toks):
    """Top-level `;`-separated token lists of a block (nested braces become one 'block' statement)."""
    out, cur, depth = [], [], 0
    for t in toks:
        v = t[1]
        if t[0] == "op" and v in ("(", "[", "{"):
            depth += 1
        elif t[0] == "op" and v in (")", "]", "}"):
            depth -= 1
        if t[0] == "op" and v == ";" and depth == 0:
            if cur:
                out.append(cur)
            cur = []
            continue
        cur.append(t)
        if depth == 0 and t[0] == "op" and v == "}":       # end of an if/for/while/try block
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def _stmt(toks):
    if not toks:
        return None
    if toks[0][1] == "final":
        toks = toks[1:]
    if len(toks) > 4 and toks[0][1] == "this" and toks[1][1] == "." and toks[3][1] == "=":
        return ("assign", "this." + toks[2][1], Parser(toks[4:]).expr(), "")
    comment = next((t[2] for t in toks if t[2]), "")
    if toks[0][1] in ("if", "for", "while", "switch", "try", "do", "return", "throw") or toks[-1][1] == "}":
        return ("unsupported", comment)
    p = Parser(toks)
    # declaration "Type[<..>] name = expr"
    if toks[0][0] == "id" and len(toks) > 3:
        q = Parser(toks)
        q.next()
        q.skip_generics()
        if q.peek()[0] == "id" and q.peek(1)[1] == "=":
            name = q.next()[1]
            q.next()
            return ("decl", name, q.expr(), comment)
    if toks[0][0] == "id" and len(toks) > 2 and toks[1][1] == "=":
        p.next()
        p.next()
        return ("assign", toks[0][1], p.expr(), comment)
    n = p.expr()
    if p.i < len(toks) and n.kind != "unsupported":
        return ("unsupported", comment)
    return ("expr", n, comment)


def parse_card_source(src: str) -> Optional[CardSource]:
    m = re.search(r"public\s+(?:final\s+)?class\s+(\w+)\s+extends\s+(\w+)", src)
    if not m:
        return None
    cls, base = m.group(1), m.group(2)
    # static fields: "private static final Type name = expr;"
    fields = {}
    for fm in re.finditer(r"(?:private|public|protected)?\s*static\s+final\s+[\w<>\[\], ?.]+\s+(\w+)\s*=\s*(.*?);\s*\n", src, re.S):
        try:
            fields[fm.group(1)] = parse_expr(fm.group(2))
        except Exception:
            fields[fm.group(1)] = UNSUP
    static_stmts = []
    for sm in re.finditer(r"\n\s*static\s*\{", src):
        d, j = 1, sm.end()
        while j < len(src) and d:
            d += (src[j] == "{") - (src[j] == "}")
            j += 1
        for st in _split_statements(tokenize(src[sm.end():j - 1])):
            x = _stmt(st)
            if x:
                static_stmts.append(x)
    cm = re.search(r"public\s+" + cls + r"\s*\(\s*UUID\s+ownerId\s*,\s*CardSetInfo\s+setInfo\s*\)\s*\{", src)
    if not cm:
        return CardSource(cls, [], [], fields, base, 1, static_stmts)
    depth, i = 1, cm.end()
    while i < len(src) and depth:
        depth += (src[i] == "{") - (src[i] == "}")
        i += 1
    toks = tokenize(src[cm.end():i - 1])
    stmts, bad, super_args = [], 0, []
    for st in _split_statements(toks):
        s = _stmt(st)
        if s is None:
            continue
        if s[0] == "expr" and s[1].kind == "call" and s[1].name == "super":
            super_args = s[1].args
            continue
        if s[0] == "unsupported":
            bad += 1
        stmts.append(s)
    return CardSource(cls, super_args, stmts, fields, base, bad, static_stmts)
