"""Formeln für Plots: sichere Auswertung von Ausdrücken über die plotbaren Größen (nur Standardbibliothek).

Ein Ausdruck ist eine Python-ähnliche Formel, z. B. ``log10(half_life_s) * n / sqrt(a)`` oder als Bedingung
``q_alpha_kev > 0 and even_odd == "gg"``. Erlaubt sind die Namen der Größen, Zahlen, Text in
Anführungszeichen (für Vergleiche mit Kategorien), die Grundrechenarten, ``**`` bzw. ``^`` als Potenz,
Vergleiche, ``and/or/not``, ``x if bedingung else y`` und die Funktionen aus :data:``FUNCTIONS``.

Ausgewertet wird ein vorab geprüfter Syntaxbaum (Whitelist), nie beliebiger Python-Code. Alle Zahlen
werden als Gleitkommazahlen gerechnet, damit z. B. ``9^9^9`` nicht hängt, sondern als Überlauf endet.
Fehlt eine benutzte Größe für ein Nuklid oder ist das Ergebnis nicht definiert (Division durch null,
Logarithmus einer negativen Zahl, Überlauf), ist der Wert ``None`` und der Punkt fällt weg.
"""

from __future__ import annotations

import ast
import difflib
import io
import math
import tokenize
from dataclasses import dataclass
from typing import Any, Iterable


class FormulaError(ValueError):
    """Ausdruck nicht lesbar oder nicht erlaubt."""


def _f1(fn):
    return lambda x: float(fn(x))


#: Erlaubte Funktionen (Name → Funktion); Ergebnisse immer als Gleitkommazahl
FUNCTIONS: dict[str, Any] = {
    "sqrt": math.sqrt, "exp": math.exp, "log": math.log, "ln": math.log, "log10": math.log10, "lg": math.log10,
    "log2": math.log2, "abs": lambda x: float(abs(x)), "min": lambda *a: float(min(a)),
    "max": lambda *a: float(max(a)), "floor": _f1(math.floor), "ceil": _f1(math.ceil),
    "round": lambda x, nd=0: float(round(x, int(nd))),
    "sin": math.sin, "cos": math.cos, "tan": math.tan, "atan": math.atan, "sinh": math.sinh,
    "cosh": math.cosh, "tanh": math.tanh, "cbrt": lambda x: math.copysign(abs(x) ** (1 / 3), x),
}
#: Hinweis zur Rangfolge (Editor-Hilfe, Tooltips, Handbuch)
PRECEDENCE_NOTE = ("Klammern sind erlaubt und klären die Reihenfolge. Ohne Klammern bindet and stärker als or: "
                   "a or b and c bedeutet a or (b and c); not bindet am stärksten, Vergleiche stärker als "
                   "and/or. Magische Zahlen: z_magic, n_magic, a_magic, doubly_magic (1 = ja), "
                   "z. B. (z_magic or n_magic) and not stable.")
#: Konstanten
CONSTANTS: dict[str, float] = {"pi": math.pi, "e": math.e, "ln2": math.log(2)}

_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
_UNARY = (ast.UAdd, ast.USub, ast.Not)
_CMP = (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)


class _Check(ast.NodeTransformer):
    """Prüft den Baum gegen die Whitelist; ``^`` wird zur Potenz, ganze Zahlen werden float."""

    def __init__(self, known: set[str]):
        self.known = known
        self.names: list[str] = []

    def generic_visit(self, node):
        raise FormulaError(f"nicht erlaubt: {type(node).__name__}")

    def visit_Expression(self, node):
        node.body = self.visit(node.body)
        return node

    def visit_BinOp(self, node):
        if not isinstance(node.op, _BINOPS):
            raise FormulaError(f"Rechenzeichen nicht erlaubt: {type(node.op).__name__}")
        node.left, node.right = self.visit(node.left), self.visit(node.right)
        return node

    def visit_UnaryOp(self, node):
        if not isinstance(node.op, _UNARY):
            raise FormulaError(f"Rechenzeichen nicht erlaubt: {type(node.op).__name__}")
        node.operand = self.visit(node.operand)
        return node

    def visit_BoolOp(self, node):
        node.values = [self.visit(v) for v in node.values]
        return node

    def visit_Compare(self, node):
        if not all(isinstance(op, _CMP) for op in node.ops):
            raise FormulaError("nur Vergleiche ==, !=, <, <=, >, >= erlaubt")
        node.left = self.visit(node.left)
        node.comparators = [self.visit(c) for c in node.comparators]
        return node

    def visit_IfExp(self, node):
        node.test, node.body, node.orelse = self.visit(node.test), self.visit(node.body), self.visit(node.orelse)
        return node

    def visit_Call(self, node):
        if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
            name = node.func.id if isinstance(node.func, ast.Name) else "?"
            raise FormulaError(f"unbekannte Funktion: {name} (erlaubt: {', '.join(FUNCTIONS)})")
        if node.keywords or any(isinstance(a, ast.Starred) for a in node.args):
            raise FormulaError("Funktionen nur mit einfachen Argumenten aufrufen")
        node.args = [self.visit(a) for a in node.args]
        return node

    def visit_Name(self, node):
        if node.id in FUNCTIONS:
            raise FormulaError(f"{node.id} ist eine Funktion: {node.id}(…)")
        if node.id not in CONSTANTS:
            if node.id not in self.known:
                near = difflib.get_close_matches(node.id, sorted(self.known), n=3)
                hint = f" – gemeint: {', '.join(near)}?" if near else ""
                raise FormulaError(f"unbekannte Größe: {node.id}{hint}")
            if node.id not in self.names:
                self.names.append(node.id)
        return node

    def visit_Constant(self, node):
        v = node.value
        if isinstance(v, bool) or isinstance(v, str):
            return node
        if isinstance(v, (int, float)):
            return ast.copy_location(ast.Constant(float(v)), node)
        raise FormulaError(f"nicht erlaubter Wert: {v!r}")


@dataclass(frozen=True)
class Expression:
    """Geprüfter Ausdruck; ``names`` = benutzte Größen in der Reihenfolge des Auftretens."""
    text: str
    names: tuple[str, ...]
    code: Any

    def __call__(self, values: dict[str, Any]) -> Any:
        return evaluate(self, values)


def _caret_to_power(src: str) -> str:
    """``^`` als Potenz (wie in Formeln üblich: rechtsassoziativ, Vorrang vor * und /), nicht in Texten."""
    if "^" not in src:
        return src
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    except (tokenize.TokenError, SyntaxError):
        return src.replace("^", "**")
    out = [(t.type, "**" if t.type == tokenize.OP and t.string == "^" else t.string) for t in toks]
    return tokenize.untokenize(out).strip()


def compile_expression(text: str, known: Iterable[str]) -> Expression:
    """Ausdruck prüfen und übersetzen. ``known``: erlaubte Namen der Größen."""
    src = (text or "").strip()
    if not src:
        raise FormulaError("leerer Ausdruck")
    try:
        tree = ast.parse(_caret_to_power(src), mode="eval")
    except SyntaxError as e:
        raise FormulaError(f"Ausdruck nicht lesbar: {e.msg}") from None
    check = _Check(set(known))
    tree = ast.fix_missing_locations(check.visit(tree))
    return Expression(src, tuple(check.names), compile(tree, "<Formel>", "eval"))


_GLOBALS = {"__builtins__": {}, **FUNCTIONS, **CONSTANTS}


def evaluate(expr: Expression, values: dict[str, Any]) -> Any:
    """Wert des Ausdrucks; ``None``, wenn eine benutzte Größe fehlt oder das Ergebnis undefiniert ist."""
    local: dict[str, Any] = {}
    for name in expr.names:
        v = values.get(name)
        if v is None:
            return None
        local[name] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v
    try:
        res = eval(expr.code, _GLOBALS, local)  # noqa: S307 – Baum ist geprüft (Whitelist), keine Builtins
    except (ArithmeticError, ValueError, TypeError):
        return None
    if isinstance(res, bool):
        return res
    if isinstance(res, (int, float)):
        res = float(res)
        return res if math.isfinite(res) else None
    if isinstance(res, complex):
        return None
    return res
