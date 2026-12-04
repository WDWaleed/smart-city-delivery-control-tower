"""Static AST scan ensuring no forbidden third-party solvers are imported in delivery/."""

import ast
from pathlib import Path

FORBIDDEN_MODULES = {
    "networkx",
    "simpleai",
    "aima",
    "gym",
    "gymnasium",
    "constraint",
    "ortools",
}

FORBIDDEN_DOTTED_MODULES = {
    "scipy.sparse.csgraph",
    "scipy.optimize",
    "pgmpy.sampling",
}

FORBIDDEN_FROM_SCIPY = {
    "csgraph",
    "optimize",
}


def check_forbidden_imports(file_path: Path, rel_path: Path | None = None):
    with open(file_path, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=str(file_path))

    in_risk_pkg = False
    if rel_path is not None:
        parts = rel_path.parts
        in_risk_pkg = len(parts) >= 2 and parts[0] == "delivery" and parts[1] == "risk"

    violations = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod_root = alias.name.split(".")[0]
                if mod_root in FORBIDDEN_MODULES or any(
                    alias.name == f or alias.name.startswith(f + ".")
                    for f in FORBIDDEN_DOTTED_MODULES
                ):
                    violations.append((node.lineno, alias.name))
                elif mod_root == "pgmpy" and not in_risk_pkg:
                    violations.append((node.lineno, f"{alias.name} (allowed only in delivery/risk/)"))
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                mod_root = node.module.split(".")[0]
                if mod_root in FORBIDDEN_MODULES or any(
                    node.module == f or node.module.startswith(f + ".")
                    for f in FORBIDDEN_DOTTED_MODULES
                ):
                    violations.append((node.lineno, node.module))
                elif mod_root == "pgmpy" and not in_risk_pkg:
                    violations.append((node.lineno, f"{node.module} (allowed only in delivery/risk/)"))
                if node.module == "scipy.sparse":
                    for alias in node.names:
                        if alias.name == "csgraph":
                            violations.append((node.lineno, "scipy.sparse.csgraph"))
                elif node.module == "scipy":
                    for alias in node.names:
                        if alias.name in FORBIDDEN_FROM_SCIPY:
                            violations.append((node.lineno, f"scipy.{alias.name}"))
                elif node.module == "pgmpy":
                    for alias in node.names:
                        if alias.name == "sampling":
                            violations.append((node.lineno, "pgmpy.sampling"))
    return violations


def test_no_forbidden_imports_in_delivery():
    project_root = Path(__file__).resolve().parent.parent
    delivery_dir = project_root / "delivery"

    all_violations = {}
    for py_file in delivery_dir.rglob("*.py"):
        rel = py_file.relative_to(project_root)
        v = check_forbidden_imports(py_file, rel)
        if v:
            all_violations[str(rel)] = v

    assert not all_violations, f"Forbidden solver imports detected: {all_violations}"
