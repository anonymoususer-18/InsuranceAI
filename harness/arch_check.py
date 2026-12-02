"""Architecture fitness checks: turns the invariants in AGENTS.md into failing checks.

Usage:  python harness/arch_check.py [--json]

Every violation prints: rule id, file, problem, and HOW TO FIX — so an agent can act on it directly.
Stdlib only.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVICES_DIR = ROOT / "services"
REGISTRY = json.loads((ROOT / "harness" / "services.json").read_text(encoding="utf-8"))
PY_SERVICES = {s["name"]: s for s in REGISTRY["python_services"]}

REQUIRED_FILES = [
    "app/__init__.py",
    "app/main.py",
    "app/config.py",
    "app/db.py",
    "app/models.py",
    "app/schemas.py",
    "app/routes.py",
    "requirements.txt",
    "Dockerfile",
    "CLAUDE.md",
    "tests/conftest.py",
]

# Request models that must never carry money fields (invariant 3: money is server-side).
MONEY_FREE_MODELS = {
    "policy-service": ["PolicyCreate"],
    "payment-service": ["PaymentCreate", "PaymentConfirm"],
    "claims-service": [],
}
MONEY_FIELD = re.compile(r"(premium|price|amount|gst|total)", re.I)

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"AKIA[0-9A-Z]{16}"),  # AWS access key id
    re.compile(
        r"""(?i)(secret|password|passwd|api[_-]?key|token)\s*[:=]\s*["'](?!dev-only-)[^"'\s]{12,}["']"""
    ),
]
SECRET_ALLOWLIST = {"tok_visa_success", "tok_visa_fail"}


@dataclass
class Violation:
    rule: str
    file: str
    problem: str
    fix: str


violations: list[Violation] = []


def fail(rule: str, file: Path | str, problem: str, fix: str) -> None:
    rel = str(Path(file).relative_to(ROOT)) if isinstance(file, Path) else file
    violations.append(Violation(rule, rel.replace("\\", "/"), problem, fix))


def py_files(base: Path, include_tests: bool = True):
    for p in base.rglob("*.py"):
        if "__pycache__" in p.parts or ".venv" in p.parts:
            continue
        if not include_tests and "tests" in p.parts:
            continue
        yield p


def imported_modules(tree: ast.AST) -> set[str]:
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
    return mods


# ---------------------------------------------------------------- rules


def r1_registry_matches_disk() -> None:
    on_disk = {p.name for p in SERVICES_DIR.iterdir() if p.is_dir()}
    for missing in sorted(set(PY_SERVICES) - on_disk):
        fail(
            "R1",
            "harness/services.json",
            f"{missing} is registered but has no directory",
            f"Create services/{missing}/ or remove it from harness/services.json",
        )
    for extra in sorted(on_disk - set(PY_SERVICES)):
        fail(
            "R1",
            f"services/{extra}",
            "service directory not registered",
            "Add it to harness/services.json (name, port, prefix, env, depends_on)",
        )
    if len(PY_SERVICES) < 6:
        fail(
            "R1",
            "harness/services.json",
            f"only {len(PY_SERVICES)} services registered",
            "The project requires at least 6 microservices",
        )


def r2_required_files() -> None:
    for name in PY_SERVICES:
        base = SERVICES_DIR / name
        for rel in REQUIRED_FILES:
            if not (base / rel).exists():
                fail(
                    "R2",
                    base / rel if base.exists() else f"services/{name}/{rel}",
                    "required file missing",
                    "Copy the structure of an existing service",
                )
        tests = list((base / "tests").glob("test_*.py")) if (base / "tests").exists() else []
        if not tests:
            fail("R2", f"services/{name}/tests", "no test_*.py files", "Add pytest tests")
        main = base / "app" / "main.py"
        if main.exists() and "create_app(" not in main.read_text(encoding="utf-8"):
            fail(
                "R2",
                main,
                "app not built with insurehub_common.create_app",
                "Use create_app(...) so /health, logging and error handling are standard",
            )


def r3_service_isolation() -> None:
    other_tokens = {n: {n.replace("-", "_"), n.split("-")[0] + ".db"} for n in PY_SERVICES}
    for name in PY_SERVICES:
        base = SERVICES_DIR / name
        if not base.exists():
            continue
        for f in py_files(base):
            text = f.read_text(encoding="utf-8")
            try:
                mods = imported_modules(ast.parse(text))
            except SyntaxError as exc:
                fail("R3", f, f"syntax error: {exc}", "Fix the syntax error")
                continue
            for mod in mods:
                if mod == "services" or mod.startswith("services."):
                    fail(
                        "R3",
                        f,
                        f"imports '{mod}' (another service's code)",
                        "Call the other service over HTTP via app/clients.py",
                    )
                for other, tokens in other_tokens.items():
                    if other != name and mod.split(".")[0] in tokens:
                        fail(
                            "R3",
                            f,
                            f"imports '{mod}' from {other}",
                            "Services may not share code; use HTTP or insurehub_common",
                        )
            for other, tokens in other_tokens.items():
                db_name = next(t for t in tokens if t.endswith(".db"))
                if other != name and db_name in text:
                    fail(
                        "R3",
                        f,
                        f"references {other}'s database '{db_name}'",
                        "Database-per-service: read that data through the owning service's API",
                    )
            if "sys.path" in text and "tests" not in f.parts:
                fail("R3", f, "manipulates sys.path", "Install packages instead of path hacks")


def r4_shared_has_no_domain() -> None:
    shared = ROOT / "shared" / "python" / "insurehub_common"
    for f in py_files(shared):
        mods = imported_modules(ast.parse(f.read_text(encoding="utf-8")))
        for mod in mods:
            if mod == "app" or mod.startswith("app."):
                fail(
                    "R4",
                    f,
                    f"shared library imports service module '{mod}'",
                    "insurehub_common must stay infrastructure-only",
                )


def r5_registry_consistency() -> None:
    gateway_cfg = (ROOT / "gateway" / "src" / "config.js").read_text(encoding="utf-8")
    compose_file = ROOT / "docker-compose.yml"
    compose = compose_file.read_text(encoding="utf-8") if compose_file.exists() else ""
    sonar_file = ROOT / "sonar-project.properties"
    sonar = sonar_file.read_text(encoding="utf-8") if sonar_file.exists() else ""
    for name, svc in PY_SERVICES.items():
        pattern = re.compile(
            rf"name:\s*'{re.escape(name)}',\s*prefix:\s*'{re.escape(svc['prefix'])}',"
            rf"\s*env:\s*'{svc['env']}',\s*port:\s*{svc['port']}"
        )
        if not pattern.search(gateway_cfg):
            fail(
                "R5",
                "gateway/src/config.js",
                f"route for {name} missing or out of sync",
                f"Add {{ name: '{name}', prefix: '{svc['prefix']}', env: '{svc['env']}', "
                f"port: {svc['port']} }} to ROUTES",
            )
        if f"\n  {name}:" not in compose:
            fail(
                "R5",
                "docker-compose.yml",
                f"no compose service '{name}'",
                "Add a service block (build, env, healthcheck)",
            )
        if f"services/{name}/app" not in sonar:
            fail(
                "R5",
                "sonar-project.properties",
                f"{name} not in sonar.sources",
                f"Add services/{name}/app to sonar.sources and its coverage.xml to reportPaths",
            )
        routes = SERVICES_DIR / name / "app" / "routes.py"
        if routes.exists() and f'prefix="{svc["prefix"]}"' not in routes.read_text(
            encoding="utf-8"
        ):
            fail(
                "R5",
                routes,
                f"router prefix does not match registry '{svc['prefix']}'",
                "Keep APIRouter(prefix=...) identical to harness/services.json",
            )


def r6_money_server_side() -> None:
    for name, models in MONEY_FREE_MODELS.items():
        schemas = SERVICES_DIR / name / "app" / "schemas.py"
        if not schemas.exists():
            continue
        tree = ast.parse(schemas.read_text(encoding="utf-8"))
        classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
        for model in models:
            cls = classes.get(model)
            if cls is None:
                fail("R6", schemas, f"expected request model {model}", "Restore the model")
                continue
            fields = [
                s.target.id
                for s in cls.body
                if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)
            ]
            for field in filter(MONEY_FIELD.search, fields):
                fail(
                    "R6",
                    schemas,
                    f"{model}.{field} accepts money from client",
                    "Read prices from the owning service server-side, never the body",
                )
            src = ast.get_source_segment(schemas.read_text(encoding="utf-8"), cls) or ""
            if 'extra="forbid"' not in src:
                fail(
                    "R6",
                    schemas,
                    f"{model} does not forbid unknown fields",
                    'Add model_config = ConfigDict(extra="forbid")',
                )


def r7_internal_routes_guarded() -> None:
    for name in PY_SERVICES:
        for f in (SERVICES_DIR / name / "app").glob("*.py"):
            text = f.read_text(encoding="utf-8")
            for node in ast.walk(ast.parse(text)):
                if not (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "APIRouter"):
                    continue
                prefix = next(
                    (
                        k.value.value
                        for k in node.keywords
                        if k.arg == "prefix" and isinstance(k.value, ast.Constant)
                    ),
                    "",
                )
                segment = ast.get_source_segment(text, node) or ""
                if prefix.startswith("/internal") and "require_internal_token" not in segment:
                    fail(
                        "R7",
                        f,
                        f"router '{prefix}' lacks require_internal_token",
                        "Add dependencies=[Depends(require_internal_token)] to the APIRouter",
                    )


def r8_no_hardcoded_secrets() -> None:
    targets = [
        *SERVICES_DIR.rglob("*.py"),
        *(ROOT / "shared").rglob("*.py"),
        *(ROOT / "gateway" / "src").rglob("*.js"),
        *(ROOT / "frontend" / "src").rglob("*.js*"),
    ]
    for f in targets:
        if "tests" in f.parts or "test" in f.parts or "__pycache__" in f.parts:
            continue
        for lineno, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if "noqa: S105" in line or any(a in line for a in SECRET_ALLOWLIST):
                continue
            if any(p.search(line) for p in SECRET_PATTERNS):
                fail(
                    "R8",
                    f"{f.relative_to(ROOT)}:{lineno}".replace("\\", "/"),
                    "possible hard-coded secret",
                    "Load it from an environment variable",
                )


def main() -> int:
    for rule in (
        r1_registry_matches_disk,
        r2_required_files,
        r3_service_isolation,
        r4_shared_has_no_domain,
        r5_registry_consistency,
        r6_money_server_side,
        r7_internal_routes_guarded,
        r8_no_hardcoded_secrets,
    ):
        rule()
    if "--json" in sys.argv:
        print(json.dumps([asdict(v) for v in violations], indent=2))
    elif violations:
        print(f"Architecture check FAILED with {len(violations)} violation(s):\n")
        for v in violations:
            print(f"[{v.rule}] {v.file}\n    problem: {v.problem}\n    fix:     {v.fix}")
    else:
        print(f"Architecture check passed: {len(PY_SERVICES)} services, 8 rule groups (R1-R8).")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
