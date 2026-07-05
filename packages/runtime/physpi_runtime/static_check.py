"""AST whitelist check — the `static` stage of validate (docs/02 §3).

Rejects at the AST level (simple, explainable), the container provides
defense in depth. Errors carry {line, code, message, hint} with hints
written for the LLM that will read them.
"""

from __future__ import annotations

import ast
from typing import Optional

ALLOWED_IMPORT_ROOTS = {"genesis", "physpi_sdk", "numpy", "math", "typing"}

BANNED_CALL_NAMES = {"eval", "exec", "compile", "__import__", "open", "input",
                     "breakpoint", "globals", "locals", "vars", "getattr",
                     "setattr", "delattr"}

BANNED_ATTR_CHAINS = {"os.system", "os.popen", "os.remove", "os.unlink",
                      "subprocess", "socket", "requests", "shutil", "ctypes"}


def _err(line: Optional[int], code: str, message: str, hint: str) -> dict:
    return {"line": line, "code": code, "message": message, "hint": hint}


def static_check(code: str) -> list[dict]:
    """Return a list of errors; empty list == pass."""
    errors: list[dict] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [_err(e.lineno, "SYNTAX_ERROR", f"python syntax error: {e.msg}",
                     "fix the syntax before anything else")]

    saw_run_call = False
    saw_track_call = False

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in ALLOWED_IMPORT_ROOTS:
                    errors.append(_err(
                        node.lineno, "IMPORT_FORBIDDEN",
                        f"import of '{alias.name}' is not allowed in sandboxed sim scripts",
                        f"only {sorted(ALLOWED_IMPORT_ROOTS)} may be imported; "
                        "file/network/process access is provided by the harness, not the script"))
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if node.level > 0 or root not in ALLOWED_IMPORT_ROOTS:
                errors.append(_err(
                    node.lineno, "IMPORT_FORBIDDEN",
                    f"import from '{node.module or '.'}' is not allowed",
                    f"only {sorted(ALLOWED_IMPORT_ROOTS)} may be imported"))
        elif isinstance(node, ast.Call):
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else None
            if name in BANNED_CALL_NAMES:
                errors.append(_err(
                    node.lineno, "CALL_FORBIDDEN",
                    f"call to '{name}()' is not allowed",
                    "sim scripts may only build scenes and register callbacks; "
                    "no dynamic code, file or introspection primitives"))
            attr_chain = _attr_chain(fn)
            if attr_chain:
                for banned in BANNED_ATTR_CHAINS:
                    if attr_chain == banned or attr_chain.startswith(banned + "."):
                        errors.append(_err(
                            node.lineno, "CALL_FORBIDDEN",
                            f"call to '{attr_chain}' is not allowed",
                            "process/network/filesystem access is blocked in the sandbox"))
                if attr_chain.endswith(".run") and attr_chain.split(".")[0] in ("pp", "physpi_sdk"):
                    saw_run_call = True
                if attr_chain.endswith(".track") and attr_chain.split(".")[0] in ("pp", "physpi_sdk"):
                    saw_track_call = True
                    # entities must be named with a literal (checkers reference them)
                    if node.args and not isinstance(node.args[0], ast.Constant):
                        errors.append(_err(
                            node.lineno, "TRACK_NAME_NOT_LITERAL",
                            "pp.track() first argument should be a string literal",
                            "use a fixed semantic name like pp.track(\"ball\", ball) so "
                            "trace queries and checkers can reference it"))
        elif isinstance(node, (ast.AsyncFunctionDef, ast.Await, ast.AsyncFor, ast.AsyncWith)):
            errors.append(_err(
                getattr(node, "lineno", None), "ASYNC_FORBIDDEN",
                "async constructs are not allowed",
                "write a plain synchronous build(scene) function"))

    if not saw_run_call:
        errors.append(_err(
            None, "MISSING_RUN",
            "script never calls physpi_sdk.run(build, duration_s=...)",
            "end the script with pp.run(build, duration_s=<seconds>) — the harness "
            "owns init/recording/tracing and only runs through this entry point"))
    if not saw_track_call:
        errors.append(_err(
            None, "MISSING_TRACK",
            "script never calls pp.track()",
            "register every entity you want evaluated: pp.track(\"name\", entity)"))
    return errors


def _attr_chain(node) -> Optional[str]:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None
