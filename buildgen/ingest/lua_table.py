"""Minimal parser for Lua *data* files (no code execution).

Path of Building ships its game data as Lua source. Most of it is plain table
literals, but skill files also contain function bodies, function calls such as
``mod("X", "INC", 10)`` and references such as ``SkillType.Slam``. This module
turns those files into Python values without running any Lua:

* tables            -> ``dict`` (keys may be ``int`` or ``str``) or ``list``
                       when every key is a consecutive positional index
* strings / numbers -> ``str`` / ``int`` / ``float``
* ``true``/``false``/``nil`` -> ``True``/``False``/``None``
* ``a.b.c``         -> ``Ref("a.b.c")``
* ``f(args)``       -> ``Call("f", [args])``
* ``function ... end`` -> ``FUNCTION`` (body skipped)
* arithmetic / concatenation -> ``Expr("<source text>")``
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterator

__all__ = ["Ref", "Call", "Expr", "FUNCTION", "parse_return", "iter_assignments", "LuaParseError"]


class LuaParseError(ValueError):
    pass


@dataclass(frozen=True)
class Ref:
    name: str

    def __str__(self) -> str:  # pragma: no cover - convenience
        return self.name


@dataclass
class Call:
    name: str
    args: list = field(default_factory=list)


@dataclass(frozen=True)
class Expr:
    text: str


class _Function:
    def __repr__(self) -> str:
        return "FUNCTION"


FUNCTION = _Function()

_TOKEN_RE = re.compile(
    r"""
    (?P<ws>\s+)
  | (?P<bcomment>--\[(?P<beq>=*)\[.*?\](?P=beq)\])
  | (?P<lcomment>--[^\n]*)
  | (?P<lstring>\[(?P<leq>=*)\[.*?\](?P=leq)\])
  | (?P<string>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')
  | (?P<number>0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>\.\.\.|\.\.|==|~=|<=|>=|//|::|[{}\[\]=,;()+\-*/%^#<>.:&|~])
    """,
    re.VERBOSE | re.DOTALL,
)

_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'", "a": "\a",
            "b": "\b", "f": "\f", "v": "\v", "0": "\0", "\n": "\n"}

_BLOCK_OPEN = {"function", "if", "do", "repeat"}
_BINARY_OPS = {"+", "-", "*", "/", "%", "^", "..", "//", "==", "~=", "<", ">", "<=", ">=", "and", "or"}


def _unescape(body: str) -> str:
    out = []
    i = 0
    while i < len(body):
        c = body[i]
        if c != "\\":
            out.append(c)
            i += 1
            continue
        nxt = body[i + 1] if i + 1 < len(body) else ""
        if nxt.isdigit():
            m = re.match(r"\d{1,3}", body[i + 1:])
            out.append(chr(int(m.group(0))))
            i += 1 + len(m.group(0))
        elif nxt == "x":
            out.append(chr(int(body[i + 2:i + 4], 16)))
            i += 4
        elif nxt == "u" and body[i + 2:i + 3] == "{":
            end = body.index("}", i)
            out.append(chr(int(body[i + 3:end], 16)))
            i = end + 1
        else:
            out.append(_ESCAPES.get(nxt, nxt))
            i += 2
    return "".join(out)


class _Tokens:
    __slots__ = ("kinds", "values", "starts", "pos", "src")

    def __init__(self, src: str):
        self.src = src
        kinds, values, starts = [], [], []
        pos = 0
        n = len(src)
        while pos < n:
            m = _TOKEN_RE.match(src, pos)
            if not m:
                raise LuaParseError(f"unexpected character {src[pos]!r} at offset {pos}")
            kind = m.lastgroup
            if kind in ("beq", "leq"):
                kind = "bcomment" if m.group("bcomment") else "lstring"
            text = m.group(0)
            if kind not in ("ws", "bcomment", "lcomment"):
                if kind == "string":
                    kinds.append("string")
                    values.append(_unescape(text[1:-1]))
                elif kind == "lstring":
                    eq = len(m.group("leq") or "")
                    body = text[2 + eq:-2 - eq]
                    if body.startswith("\n"):
                        body = body[1:]
                    kinds.append("string")
                    values.append(body)
                elif kind == "number":
                    kinds.append("number")
                    if text[:2] in ("0x", "0X"):
                        values.append(int(text, 16))
                    elif re.fullmatch(r"\d+", text):
                        values.append(int(text))
                    else:
                        values.append(float(text))
                else:
                    kinds.append(kind)
                    values.append(text)
                starts.append(pos)
            pos = m.end()
        kinds.append("eof")
        values.append(None)
        starts.append(n)
        self.kinds, self.values, self.starts, self.pos = kinds, values, starts, 0

    def peek(self, k: int = 0):
        return self.kinds[self.pos + k], self.values[self.pos + k]

    def next(self):
        kv = self.kinds[self.pos], self.values[self.pos]
        self.pos += 1
        return kv

    def expect(self, value: str):
        kind, val = self.next()
        if val != value or kind not in ("op", "name"):
            raise LuaParseError(f"expected {value!r}, got {val!r} at offset {self.starts[self.pos - 1]}")

    def is_op(self, value: str, k: int = 0) -> bool:
        kind, val = self.peek(k)
        return kind in ("op", "name") and val == value


def _skip_function(t: _Tokens) -> None:
    """Skip a ``function(...) ... end`` construct. Current token is just after ``function``."""
    depth = 1
    while depth:
        kind, val = t.next()
        if kind == "eof":
            raise LuaParseError("unterminated function body")
        if kind != "name":
            continue
        if val in _BLOCK_OPEN:
            depth += 1
        elif val in ("for", "while"):
            # their ``do`` opens the block; don't double count
            depth += 0
        elif val == "end" or val == "until":
            depth -= 1


def _parse_value(t: _Tokens) -> Any:
    start_pos = t.pos
    value = _parse_primary(t)
    kind, val = t.peek()
    if (kind == "op" or kind == "name") and val in _BINARY_OPS:
        while True:
            kind, val = t.peek()
            if (kind == "op" or kind == "name") and val in _BINARY_OPS:
                t.next()
                _parse_primary(t)
            else:
                break
        src = t.src[t.starts[start_pos]:t.starts[t.pos]].strip()
        return Expr(src)
    return value


def _parse_primary(t: _Tokens) -> Any:
    kind, val = t.next()
    if kind == "string" or kind == "number":
        return val
    if kind == "op":
        if val == "{":
            return _parse_table(t)
        if val == "-" or val == "#":
            inner = _parse_primary(t)
            if val == "-" and isinstance(inner, (int, float)):
                return -inner
            return Expr(f"{val}{inner}")
        if val == "(":
            inner = _parse_value(t)
            t.expect(")")
            return inner
    if kind == "name":
        if val == "true":
            return True
        if val == "false":
            return False
        if val == "nil":
            return None
        if val == "not":
            return Expr(f"not {_parse_primary(t)}")
        if val == "function":
            _skip_function(t)
            return FUNCTION
        name = val
        while True:
            if t.is_op(".") or t.is_op(":"):
                t.next()
                _, part = t.next()
                name = f"{name}.{part}"
            elif t.is_op("["):
                t.next()
                key = _parse_value(t)
                t.expect("]")
                name = f"{name}[{key!r}]"
            elif t.is_op("("):
                t.next()
                args = []
                while not t.is_op(")"):
                    args.append(_parse_value(t))
                    if t.is_op(","):
                        t.next()
                t.expect(")")
                return Call(name, args)
            elif t.peek()[0] == "string" or t.is_op("{"):
                # f"str" / f{...} call sugar
                return Call(name, [_parse_primary(t)])
            else:
                return Ref(name)
    raise LuaParseError(f"unexpected token {val!r} at offset {t.starts[t.pos - 1]}")


def _parse_table(t: _Tokens) -> Any:
    items: dict = {}
    next_index = 1
    while True:
        if t.is_op("}"):
            t.next()
            break
        if t.is_op("["):
            t.next()
            key = _parse_value(t)
            t.expect("]")
            t.expect("=")
            items[key] = _parse_value(t)
        elif t.peek()[0] == "name" and t.is_op("=", 1):
            _, key = t.next()
            t.next()
            items[key] = _parse_value(t)
        else:
            items[next_index] = _parse_value(t)
            next_index += 1
        if t.is_op(",") or t.is_op(";"):
            t.next()
    if items and all(isinstance(k, int) for k in items) and sorted(items) == list(range(1, len(items) + 1)):
        return [items[i] for i in range(1, len(items) + 1)]
    if not items:
        return {}
    return items


def parse_return(src: str) -> Any:
    """Parse a file of the form ``return <value>`` (comments allowed)."""
    t = _Tokens(src)
    while not t.is_op("return"):
        if t.peek()[0] == "eof":
            raise LuaParseError("no 'return' statement found")
        t.next()
    t.next()
    return _parse_value(t)


def iter_assignments(src: str, table_name: str) -> Iterator[tuple[Any, Any]]:
    """Yield ``(key, value)`` for every ``table_name[key] = value`` statement in a file.

    Everything else (wrapper functions, local statements) is skipped token by token.
    """
    t = _Tokens(src)
    while t.peek()[0] != "eof":
        kind, val = t.peek()
        if kind == "name" and val == table_name and t.is_op("[", 1):
            t.next()
            t.next()
            key = _parse_value(t)
            t.expect("]")
            if t.is_op("="):
                t.next()
                yield key, _parse_value(t)
            continue
        t.next()


def iter_fields(src: str, table_name: str) -> Iterator[tuple[str, Any]]:
    """Yield ``(field, value)`` for every ``table_name.field = value`` statement in a file."""
    t = _Tokens(src)
    while t.peek()[0] != "eof":
        kind, val = t.peek()
        if kind == "name" and val == table_name and t.is_op(".", 1) and t.peek(2)[0] == "name" and t.is_op("=", 3):
            t.next()
            t.next()
            _, field = t.next()
            t.next()
            yield field, _parse_value(t)
            continue
        t.next()


def to_jsonable(value: Any) -> Any:
    """Convert parser output to JSON-serialisable data (refs and calls become tagged dicts)."""
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_jsonable(v) for v in value]
    if isinstance(value, Ref):
        return {"$ref": value.name}
    if isinstance(value, Call):
        return {"$call": value.name, "args": to_jsonable(value.args)}
    if isinstance(value, Expr):
        return {"$expr": value.text}
    if value is FUNCTION:
        return {"$function": True}
    return value
