"""Work out which fields the ``main`` function of a Python code node returns."""

from __future__ import annotations

import ast
from collections.abc import Iterator

from .returned_fields import ReturnedFields

_NESTED_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
_NON_DICT_LITERALS = (
    ast.Constant, ast.List, ast.Tuple, ast.Set, ast.JoinedStr, ast.ListComp, ast.SetComp, ast.GeneratorExp,
)


def python_returns(code: str) -> list[ReturnedFields]:
    """Return one entry per understood ``return``; unclear ones are left out."""
    try:
        module = ast.parse(code)
    except SyntaxError as error:
        return [ReturnedFields(error.lineno or 1, problem=f"Python syntax error: {error.msg}")]
    mains = [n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == "main"]
    if not mains:
        return []  # reported by the code node checks

    main = mains[-1]
    body = list(_walk_scope(main))
    returns = [n for n in body if isinstance(n, ast.Return)]
    if not returns and not any(isinstance(n, (ast.Raise, ast.Yield, ast.YieldFrom)) for n in body):
        return [ReturnedFields(main.lineno, problem="main() never returns a value; it must return a dict")]
    analysed = (_analyse_return(main, statement) for statement in returns)
    return [fields for fields in analysed if fields is not None]


def _walk_scope(root: ast.AST) -> Iterator[ast.AST]:
    """Walk a function body without entering nested functions or classes."""
    for child in ast.iter_child_nodes(root):
        yield child
        if not isinstance(child, _NESTED_SCOPES):
            yield from _walk_scope(child)


def _analyse_return(main: ast.FunctionDef, statement: ast.Return) -> ReturnedFields | None:
    value = statement.value
    if value is None or isinstance(value, _NON_DICT_LITERALS):
        returned = "nothing" if value is None else ast.unparse(value)[:40]
        return ReturnedFields(statement.lineno, problem=f"main() returns {returned}; it must return a dict")
    if isinstance(value, ast.Dict):
        keys = _literal_keys(value)
        return None if keys is None else ReturnedFields(statement.lineno, keys, keys)
    if isinstance(value, ast.Name):
        return _analyse_variable(main, value.id, statement.lineno)
    return None


def _literal_keys(literal: ast.Dict) -> frozenset[str] | None:
    """Return the keys of a dict literal, or None if some are computed."""
    keys = [k.value if isinstance(k, ast.Constant) else None for k in literal.keys]
    return frozenset(keys) if all(isinstance(key, str) for key in keys) else None


def _analyse_variable(main: ast.FunctionDef, name: str, line: int) -> ReturnedFields | None:
    """Follow ``result = {...}; result["key"] = ...; return result``.

    Gives up as soon as the variable is used in any other way.
    """
    literals: list[frozenset[str]] = []
    added: set[str] = set()
    understood_uses = 0
    for node in ast.walk(main):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(target, ast.Name) and target.id == name for target in targets):
                keys = _literal_keys(node.value) if isinstance(node.value, ast.Dict) else None
                if keys is None or len(targets) > 1:
                    return None
                literals.append(keys)
                understood_uses += 1
        elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id == name:
            if isinstance(node.ctx, ast.Store):
                if not isinstance(node.slice, ast.Constant) or not isinstance(node.slice.value, str):
                    return None
                added.add(node.slice.value)
            elif isinstance(node.ctx, ast.Del):
                return None
            understood_uses += 1
        elif isinstance(node, ast.Return) and isinstance(node.value, ast.Name) and node.value.id == name:
            understood_uses += 1

    total_uses = sum(isinstance(node, ast.Name) and node.id == name for node in ast.walk(main))
    if not literals or total_uses != understood_uses:
        return None
    return ReturnedFields(
        line,
        always=frozenset.intersection(*literals),
        possible=frozenset.union(*literals) | added,
    )
