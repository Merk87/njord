"""Guard: no binary floating point in monetary code paths (ADR 0002)."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "njord"
MONETARY_PATHS = [
    "money.py",
    "ledger",
    "reporting",
    "accounts",
    "mortgage",
    "flows",
    "forecast",
    "savings",
    "imports",
    "planner",
    "markets",
    "close",
    "history",
    "categories",
    "api",
    "seed.py",
    "exportbackup.py",
]
# statistics returns floats (median of an even count, mean): money uses money.median instead.
FLOAT_HELPERS = {"median", "mean", "fmean", "median_low", "median_high", "geometric_mean"}
FORBIDDEN_MODEL_NAMES = {"Float", "Numeric", "REAL", "DECIMAL", "DOUBLE", "FLOAT"}


def _monetary_files() -> list[Path]:
    files: list[Path] = []
    for rel in MONETARY_PATHS:
        p = ROOT / rel
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            files.extend(sorted(p.rglob("*.py")))
    return files


def _violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text())
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            found.append(f"{path.name}:{node.lineno} float literal {node.value!r}")
        elif isinstance(node, ast.Name) and node.id == "float":
            found.append(f"{path.name}:{node.lineno} use of float")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            found.append(f"{path.name}:{node.lineno} true division (use // or Decimal)")
        elif isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Div):
            found.append(f"{path.name}:{node.lineno} true division (use // or Decimal)")
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "statistics"
            and node.attr in FLOAT_HELPERS
        ):
            found.append(f"{path.name}:{node.lineno} statistics.{node.attr} returns a float")
    return found


def test_scan_covers_the_money_module():
    assert ROOT / "money.py" in _monetary_files()


def test_monetary_code_contains_no_floats():
    problems = [v for f in _monetary_files() for v in _violations(f)]
    assert problems == []


def test_models_use_no_float_or_numeric_columns():
    models = ROOT / "models.py"
    if not models.exists():
        return
    tree = ast.parse(models.read_text())
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)
    }
    names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert names & FORBIDDEN_MODEL_NAMES == set()


def test_the_scanner_detects_a_float(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("x = 1.5\ny = float(3)\nz = 4 / 2\nm = statistics.median([1, 2])\n")
    assert len(_violations(bad)) == 4
