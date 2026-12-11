"""Does a Hermes source tree accept every call a plugin file makes into it?

A plugin backend that imports Hermes functions breaks when a release moves a module, adds a
required parameter or drops a keyword. This reads the plugin file and the Hermes tree as source
text only: nothing is imported, so it needs no virtualenv and works on a checkout, a worktree or a
`git archive` export of any tag.

    python host_calls.py <hermes-root> <plugin-file.py> [...]

Per imported name it reports:

  ok         the name is defined where the plugin imports it from, and every call binds
  moved      the module is found only through the tree's compat table
             (hermes_agent/compat/moves.py): it works in a running Hermes, not in a bare
             interpreter, and the old name is due to disappear
  FAIL       the name is missing, or a call does not bind: a missing required argument, an
             unknown keyword, too many positionals, or a FastAPI parameter default
             (`Query(...)`, `Depends(...)`, ...) left unset, which is a parameter object, not
             its value, when a route handler is called as a plain function
  unchecked  the call passes `*args` or `**kwargs`, so it cannot be bound from source

Rules of the reading:

  * A name imported from two modules under one local name in the same function (the
    `try: from new import x` / `except ImportError: from old import x` idiom) is one name with
    alternatives: it is `ok` when any alternative resolves directly, and its calls must bind
    against every alternative that resolves.
  * A module imported as a name (`from agent import learning_mutations`) has every
    `learning_mutations.<attr>` use checked the same way. `getattr(module, "name", default)` and
    `hasattr` are not attribute uses and are never reported.
  * An import inside a function is visible only inside that function.
  * Calls recognized: `name(...)`, `asyncio.to_thread(name, ...)`, `functools.partial(name, ...)`
    and `loop.run_in_executor(executor, name, ...)`.

Exit 0 = every name resolves directly and every call binds; 1 = a FAIL; 3 = no FAIL but a
`moved` name; 2 = nothing was checked (not a Hermes tree, or the file imports nothing from it).
"""

from __future__ import annotations

import ast
import os
import sys
from dataclasses import dataclass

FASTAPI_PARAM_CALLS = {"Query", "Depends", "Header", "Body", "Path", "Cookie", "Form", "File", "Security"}
INDIRECT_CALLERS = {"to_thread": 1, "partial": 1, "run_in_executor": 2}  # attribute name -> index after the callee
MAX_REEXPORT_DEPTH = 6


@dataclass(frozen=True)
class Finding:
    status: str  # "ok" | "moved" | "fail" | "unchecked"
    target: str  # dotted name in the Hermes tree
    line: int  # line in the plugin file
    detail: str = ""
    role: str = "name"  # "name" = one imported name; "use" = one call or attribute use of it


class NotChecked(Exception):
    """The inputs cannot be checked at all; never a pass."""


# --- the Hermes tree ----------------------------------------------------------
def _module_path(root: str, module: str) -> str | None:
    rel = module.replace(".", os.sep)
    for candidate in (rel + ".py", os.path.join(rel, "__init__.py")):
        full = os.path.join(root, candidate)
        if os.path.isfile(full):
            return full
    return None


def _parse(path: str) -> ast.Module:
    with open(path, encoding="utf-8") as handle:
        return ast.parse(handle.read())


def load_moves(root: str) -> dict[str, str]:
    """The tree's old-module-name -> current-module-name table, or {} when it has none."""
    path = os.path.join(root, "hermes_agent", "compat", "moves.py")
    if not os.path.isfile(path):
        return {}
    for node in ast.walk(_parse(path)):
        name, value = None, None
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name, value = node.target.id, node.value
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name, value = node.targets[0].id, node.value
        if name == "MOVES" and value is not None:
            try:
                return dict(ast.literal_eval(value))
            except (ValueError, SyntaxError):
                return {}
    return {}


def _in_tree(root: str, module: str, moves: dict[str, str]) -> bool:
    top = module.split(".")[0]
    return (os.path.isdir(os.path.join(root, top)) or os.path.isfile(os.path.join(root, top + ".py"))
            or module in moves or top in moves)


def find_definition(root: str, module: str, name: str | None, moves: dict[str, str], depth: int = 0):
    """(kind, node, module it was found in, how). kind is function|class|value|module, or None when
    missing; how is "direct", "moved -> <module>" or a "MISSING ..." reason."""
    how = "direct"
    path = _module_path(root, module)
    if path is None:
        target = moves.get(module)
        if target is None:
            return None, None, module, f"MISSING: no module {module}"
        how, module = f"moved -> {target}", target
        path = _module_path(root, module)
        if path is None:
            return None, None, module, f"MISSING: the compat table names {target}, which is absent"
    if name is None:
        return "module", None, module, how
    statements = list(_module_level(_parse(path).body))
    for node in statements:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return "function", node, module, how
        if isinstance(node, ast.ClassDef) and node.name == name:
            return "class", node, module, how
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return "value", node, module, how
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name:
            return "value", node, module, how
    for node in statements:  # re-exported from another module
        if not (isinstance(node, ast.ImportFrom) and node.module) or depth >= MAX_REEXPORT_DEPTH:
            continue
        for alias in node.names:
            if (alias.asname or alias.name) != name:
                continue
            source = node.module
            if node.level:
                base = module.split(".")
                if not path.endswith("__init__.py"):
                    base = base[:-1]
                source = ".".join(base[: len(base) - (node.level - 1)] + [node.module])
            kind, definition, where, inner = find_definition(root, source, alias.name, moves, depth + 1)
            if kind:
                return kind, definition, where, how if inner == "direct" else inner
    if _module_path(root, f"{module}.{name}"):
        return "module", None, f"{module}.{name}", how
    return None, None, module, f"MISSING: {module} defines no {name}"


def _module_level(body):
    """Statements that run when the module is imported, including those under try/if/with blocks."""
    for node in body:
        yield node
        if isinstance(node, ast.Try):
            yield from _module_level(node.body + node.orelse + node.finalbody
                                     + [inner for handler in node.handlers for inner in handler.body])
        elif isinstance(node, (ast.If, ast.With)):
            yield from _module_level(node.body + getattr(node, "orelse", []))


# --- binding a call -----------------------------------------------------------
def _parameters(kind: str, node):
    if kind == "class":
        init = next((item for item in node.body
                     if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == "__init__"), None)
        if init is None:
            return None
        args, drop_self = init.args, True
    elif kind == "function":
        args, drop_self = node.args, False
    else:
        return None
    positional = list(args.posonlyargs) + list(args.args)
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    rows = [(arg.arg, default) for arg, default in zip(positional, defaults)]
    if drop_self and rows:
        rows = rows[1:]
    kwonly = {arg.arg: default for arg, default in zip(args.kwonlyargs, args.kw_defaults)}
    return rows, kwonly, args.vararg is not None, args.kwarg is not None


def _is_fastapi_default(default) -> bool:
    if not isinstance(default, ast.Call):
        return False
    func = default.func
    return ((isinstance(func, ast.Name) and func.id in FASTAPI_PARAM_CALLS)
            or (isinstance(func, ast.Attribute) and func.attr in FASTAPI_PARAM_CALLS))


def bind(kind: str, node, positional_count: int, keywords: list[str]) -> list[str]:
    """Why the call does not bind to the definition; empty when it does (or cannot be judged)."""
    params = _parameters(kind, node)
    if params is None:
        return []
    rows, kwonly, has_vararg, has_kwarg = params
    problems = []
    if positional_count > len(rows) and not has_vararg:
        problems.append(f"{positional_count} positional arguments, the definition takes {len(rows)}")
    covered = {name for name, _default in rows[:positional_count]}
    known = {name for name, _default in rows} | set(kwonly)
    for keyword in keywords:
        if keyword not in known and not has_kwarg:
            problems.append(f"unknown keyword `{keyword}`")
        covered.add(keyword)
    for name, default in list(rows) + list(kwonly.items()):
        if name in covered:
            continue
        if default is None:
            problems.append(f"missing required argument `{name}`")
        elif _is_fastapi_default(default):
            problems.append(f"`{name}` left at its FastAPI default {ast.unparse(default)}")
    return problems


# --- the plugin file ----------------------------------------------------------
class _Reader(ast.NodeVisitor):
    """Imports and uses with the function each sits in, so a function-local import stays local."""

    def __init__(self) -> None:
        self.scopes: list[ast.AST] = []
        self.imports: list[tuple[str, str, str | None, int, ast.AST | None]] = []  # alias, module, name, line, scope
        self.calls: list[tuple[str, str | None, int, list[str], bool, int, tuple[ast.AST, ...]]] = []
        self.attributes: list[tuple[str, str, int, tuple[ast.AST, ...]]] = []

    def _scope(self) -> ast.AST | None:
        return self.scopes[-1] if self.scopes else None

    def _enter(self, node: ast.AST) -> None:
        self.scopes.append(node)
        self.generic_visit(node)
        self.scopes.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_Lambda = _enter

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module and node.level == 0:
            for alias in node.names:
                self.imports.append((alias.asname or alias.name, node.module, alias.name, node.lineno, self._scope()))

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.asname:
                self.imports.append((alias.asname, alias.name, None, node.lineno, self._scope()))

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.value, ast.Name):
            self.attributes.append((node.value.id, node.attr, node.lineno, tuple(self.scopes)))
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        callee, args = node.func, list(node.args)
        if isinstance(callee, ast.Attribute) and callee.attr in INDIRECT_CALLERS:
            skip = INDIRECT_CALLERS[callee.attr]
            if len(args) >= skip and isinstance(args[skip - 1], (ast.Name, ast.Attribute)):
                callee, args = args[skip - 1], args[skip:]
        alias, attr = None, None
        if isinstance(callee, ast.Name):
            alias = callee.id
        elif isinstance(callee, ast.Attribute) and isinstance(callee.value, ast.Name):
            alias, attr = callee.value.id, callee.attr
        if alias is not None:
            unchecked = any(isinstance(arg, ast.Starred) for arg in args) or any(kw.arg is None for kw in node.keywords)
            self.calls.append((alias, attr, len(args), [kw.arg for kw in node.keywords if kw.arg], unchecked,
                               node.lineno, tuple(self.scopes)))
        self.generic_visit(node)


def _visible(import_scope: ast.AST | None, use_scopes: tuple[ast.AST, ...]) -> bool:
    return import_scope is None or import_scope in use_scopes


def check(root: str, plugin_file: str) -> list[Finding]:
    """Every Hermes name `plugin_file` imports, resolved and bound against the tree at `root`."""
    root = os.path.abspath(root)
    if not os.path.isdir(os.path.join(root, "hermes_cli")):
        raise NotChecked(f"{root} is not a Hermes source tree (no hermes_cli/ in it)")
    moves = load_moves(root)
    reader = _Reader()
    reader.visit(_parse(plugin_file))

    groups: dict[tuple[str, ast.AST | None], list[tuple[str, str | None, int]]] = {}
    for alias, module, name, line, scope in reader.imports:
        if _in_tree(root, module, moves):
            groups.setdefault((alias, scope), []).append((module, name, line))
    if not groups:
        raise NotChecked(f"{plugin_file} imports nothing from the tree at {root}")

    findings: list[Finding] = []
    for (alias, scope), candidates in sorted(groups.items(), key=lambda item: item[1][0][2]):
        resolved = [(module, name, line, *find_definition(root, module, name, moves)) for module, name, line in candidates]
        usable = [row for row in resolved if row[3] is not None]
        first_module, first_name, first_line = candidates[0]
        label = first_module if first_name is None else f"{first_module}.{first_name}"
        if not usable:
            findings.append(Finding("fail", label, first_line, "; ".join(row[6] for row in resolved)))
            continue
        direct = [row for row in usable if row[6] == "direct"]
        best = (direct or usable)[0]
        best_label = best[0] if best[1] is None else f"{best[0]}.{best[1]}"
        others = [f"{row[0]}: {row[6]}" for row in resolved if row is not best]
        detail = "; ".join(([] if best[6] == "direct" else [best[6]]) + ([f"alternatives: {', '.join(others)}"] if others else []))
        findings.append(Finding("ok" if direct else "moved", best_label, best[2], detail))

        for _module, _name, _line, kind, node, where, _how in usable:
            if kind == "module":
                seen: set[str] = set()
                for used_alias, attr, line, scopes in reader.attributes:
                    if used_alias != alias or not _visible(scope, scopes) or attr in seen:
                        continue
                    seen.add(attr)
                    attr_kind, attr_node, _attr_where, attr_how = find_definition(root, where, attr, moves)
                    if attr_kind is None:
                        findings.append(Finding("fail", f"{where}.{attr}", line, attr_how, "use"))
                        continue
                    for call_alias, call_attr, count, keywords, unchecked, call_line, call_scopes in reader.calls:
                        if call_alias != alias or call_attr != attr or not _visible(scope, call_scopes):
                            continue
                        if unchecked:
                            findings.append(Finding("unchecked", f"{where}.{attr}", call_line, "passes *args/**kwargs", "use"))
                        elif problems := bind(attr_kind, attr_node, count, keywords):
                            findings.append(Finding("fail", f"{where}.{attr}", call_line, "; ".join(problems), "use"))
                continue
            for call_alias, call_attr, count, keywords, unchecked, call_line, call_scopes in reader.calls:
                if call_alias != alias or call_attr is not None or not _visible(scope, call_scopes):
                    continue
                target = f"{where}.{_name}"
                if unchecked:
                    findings.append(Finding("unchecked", target, call_line, "passes *args/**kwargs", "use"))
                elif problems := bind(kind, node, count, keywords):
                    findings.append(Finding("fail", target, call_line, "; ".join(problems), "use"))
    return findings


def exit_code(findings: list[Finding]) -> int:
    statuses = {finding.status for finding in findings}
    return 1 if "fail" in statuses else 3 if "moved" in statuses else 0


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    worst = 0
    for plugin_file in argv[2:]:
        try:
            findings = check(argv[1], plugin_file)
        except NotChecked as exc:
            print(f"NOT CHECKED: {exc}")
            return 2
        print(f"== {os.path.basename(plugin_file)} against {os.path.abspath(argv[1])}")
        for finding in findings:
            word = {"ok": "ok       ", "moved": "moved    ", "fail": "FAIL     ", "unchecked": "unchecked"}[finding.status]
            indent = "" if finding.role == "name" else "    "
            print(f"{indent}{word} {finding.target} (line {finding.line})" + (f": {finding.detail}" if finding.detail else ""))
        print(f"examined {sum(1 for finding in findings if finding.role == 'name')} imported name(s)")
        code = exit_code(findings)
        worst = 1 if 1 in (worst, code) else max(worst, code)
    print({0: "RESULT: every name resolves directly and every call binds",
           1: "RESULT: FAIL (see above)",
           3: "RESULT: works through the compat table; update the moved imports"}[worst])
    return worst


if __name__ == "__main__":
    sys.exit(main(sys.argv))
