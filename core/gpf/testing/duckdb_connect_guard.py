"""Find the code that opens DuckDB around `gpf.utils.duckdb_connect`.

Each DuckDB connection of gpf opens through `duckdb_connect`, which
sets the storage version of each new database file. The tests of
gpf-core and of gpf-web scan their sources with this module.
"""
from __future__ import annotations

import ast
import pathlib

FORBIDDEN_CALLS = frozenset({"connect", "execute", "sql", "query"})


def duckdb_connection_bypasses(source: str) -> list[str]:
    """Return each call or import of the source that bypasses the helper.

    A bypass is a call of `duckdb.connect`, `duckdb.execute`, `duckdb.sql`
    or `duckdb.query`, also through an alias of `duckdb`, or an import of
    `connect` from `duckdb`.
    """
    tree = ast.parse(source)
    duckdb_names = {
        alias.asname or alias.name
        for node in ast.walk(tree) if isinstance(node, ast.Import)
        for alias in node.names if alias.name == "duckdb"
    }
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "duckdb":
            found.extend(
                f"line {node.lineno}: from duckdb import {alias.name}"
                for alias in node.names if alias.name == "connect")
        if isinstance(node, ast.Call) \
                and isinstance(node.func, ast.Attribute) \
                and isinstance(node.func.value, ast.Name) \
                and node.func.value.id in duckdb_names \
                and node.func.attr in FORBIDDEN_CALLS:
            found.append(f"line {node.lineno}: duckdb.{node.func.attr}()")
    return found


def python_modules(root: pathlib.Path) -> list[pathlib.Path]:
    """Return the Python modules under root, outside hidden directories."""
    return sorted(
        path for path in root.rglob("*.py")
        if not any(
            part.startswith(".")
            for part in path.relative_to(root).parts))


def find_duckdb_connection_bypasses(
    root: pathlib.Path, *,
    allowed: frozenset[pathlib.Path] = frozenset(),
) -> dict[str, list[str]]:
    """Return the bypasses of each module under root, by relative path."""
    return {
        str(path.relative_to(root)): found
        for path in python_modules(root)
        if path not in allowed
        and (found := duckdb_connection_bypasses(path.read_text()))
    }
