# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Minimal Lua literal reader: enough for ci_names.lua / ci_name_overrides.lua / res-style files
(return <table>[, <table>]; comments; [k]=v, name=v, positional; strings, numbers, booleans, nil).
Used so the comparison also runs where Python is installed but Lua is not."""
import re

class LuaSyntax(ValueError):
    pass

_ESC = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'", "a": "\a", "b": "\b", "f": "\f", "v": "\v", "\n": "\n"}

class _P:
    def __init__(self, s):
        self.s, self.i = s, 0

    def ws(self):
        s = self.s
        while self.i < len(s):
            c = s[self.i]
            if c.isspace():
                self.i += 1
            elif s.startswith("--", self.i):
                m = re.match(r"--\[(=*)\[", s[self.i:])
                if m:
                    end = s.find("]" + m.group(1) + "]", self.i)
                    self.i = len(s) if end < 0 else end + len(m.group(1)) + 2
                else:
                    nl = s.find("\n", self.i)
                    self.i = len(s) if nl < 0 else nl + 1
            else:
                break

    def peek(self, t):
        self.ws()
        return self.s.startswith(t, self.i)

    def eat(self, t):
        if not self.peek(t):
            raise LuaSyntax("expected %r at %d: %r" % (t, self.i, self.s[self.i:self.i + 40]))
        self.i += len(t)

    def value(self):
        self.ws()
        s, c = self.s, self.s[self.i]
        if c == "{":
            return self.table()
        if c in "\"'":
            return self.string()
        if s.startswith("[[", self.i) or re.match(r"\[=+\[", s[self.i:]):
            m = re.match(r"\[(=*)\[", s[self.i:])
            end = s.find("]" + m.group(1) + "]", self.i)
            v = s[self.i + len(m.group(0)):end]
            self.i = end + len(m.group(1)) + 2
            return v[1:] if v.startswith("\n") else v
        m = re.match(r"-?(0[xX][0-9a-fA-F]+|\d+\.?\d*(?:[eE][-+]?\d+)?)", s[self.i:])
        if m:
            self.i += len(m.group(0))
            t = m.group(0)
            return int(t, 16) if "x" in t.lower() else (float(t) if any(ch in t for ch in ".eE") else int(t))
        for kw, v in (("true", True), ("false", False), ("nil", None)):
            if re.match(kw + r"\b", s[self.i:]):
                self.i += len(kw)
                return v
        raise LuaSyntax("unexpected %r at %d" % (s[self.i:self.i + 30], self.i))

    def string(self):
        q = self.s[self.i]
        self.i += 1
        out = []
        while True:
            c = self.s[self.i]
            if c == q:
                self.i += 1
                return "".join(out)
            if c == "\\":
                n = self.s[self.i + 1]
                if n.isdigit():
                    m = re.match(r"\d{1,3}", self.s[self.i + 1:])
                    out.append(chr(int(m.group(0))))
                    self.i += 1 + len(m.group(0))
                    continue
                out.append(_ESC.get(n, n))
                self.i += 2
                continue
            out.append(c)
            self.i += 1

    def table(self):
        self.eat("{")
        d, pos = {}, 1
        while not self.peek("}"):
            self.ws()
            if self.s[self.i] == "[" and not self.s.startswith("[[", self.i):
                self.i += 1
                k = self.value()
                self.eat("]")
                self.eat("=")
                d[k] = self.value()
            else:
                m = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)", self.s[self.i:])
                if m and m.group(1) not in ("true", "false", "nil"):
                    self.i += len(m.group(0))
                    d[m.group(1)] = self.value()
                else:
                    d[pos] = self.value()
                    pos += 1
            self.ws()
            if self.s[self.i] in ",;":
                self.i += 1
        self.eat("}")
        return d

def load_return(text):
    p = _P(text)
    p.eat("return")
    vals = [p.value()]
    while p.peek(","):
        p.eat(",")
        vals.append(p.value())
    return vals

def load_file(path):
    with open(path, encoding="utf-8") as f:
        return load_return(f.read())
