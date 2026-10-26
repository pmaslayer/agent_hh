from __future__ import annotations

import ast
import sys
import tomllib
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PYPROJECT_PATH = PROJECT_ROOT / "pyproject.toml"


@dataclass(frozen=True)
class Finding:
    code: str
    path: Path
    line: int
    message: str

    def format(self) -> str:
        rel_path = self.path.relative_to(PROJECT_ROOT).as_posix()
        return f"{rel_path}:{self.line}: {self.code} {self.message}"


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else "all"
    if command not in {"all", "imports", "filesystem"}:
        print("Использование: python -m scripts.architecture_lint [all|imports|filesystem]")
        return 2

    config = load_config()
    findings: list[Finding] = []
    if command in {"all", "imports"}:
        findings.extend(check_imports(config))
    if command in {"all", "filesystem"}:
        findings.extend(check_filesystem(config))

    if findings:
        print("Архитектурный линтер нашёл нарушения:")
        for finding in findings:
            print(f"  {finding.format()}")
        return 1

    print("Архитектурные правила соблюдены.")
    return 0


def load_config() -> dict[str, Any]:
    data = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8-sig"))
    return data.get("tool", {}).get("architecture", {})


def check_imports(config: dict[str, Any]) -> list[Finding]:
    source_root = PROJECT_ROOT / config.get("source_root", "src")
    business_modules = set(config.get("business_modules", []))
    interface_modules = set(config.get("interface_modules", []))
    technical_modules = set(config.get("technical_modules", []))
    composition_modules = set(config.get("composition_modules", []))
    known_modules = discover_src_modules(source_root) | composition_modules
    app_modules = business_modules | interface_modules

    findings: list[Finding] = []
    graph: dict[str, set[str]] = defaultdict(set)

    for path in source_root.rglob("*.py"):
        source_module = module_name_for_file(source_root, path)
        source_top = top_module_for_file(source_root, path)
        for imported_module, line in read_imports(path, source_module):
            target_top = top_module_for_import(imported_module)
            if not target_top or target_top == source_top or target_top not in known_modules:
                continue

            graph[source_top].add(target_top)
            is_internal_import = imported_module != f"src.{target_top}"

            if target_top in app_modules and is_internal_import:
                findings.append(
                    Finding(
                        "ARC001",
                        path,
                        line,
                        f"импорт во внутренний файл модуля запрещён: {imported_module}; "
                        f"используйте публичный вход src.{target_top}",
                    )
                )

            if source_top in business_modules and target_top in business_modules:
                findings.append(
                    Finding(
                        "ARC005",
                        path,
                        line,
                        f"прямой импорт между соседними бизнес-модулями запрещён: "
                        f"{source_top} -> {target_top}",
                    )
                )

            if source_top in technical_modules and target_top in app_modules:
                findings.append(
                    Finding(
                        "ARC003",
                        path,
                        line,
                        f"общий технический модуль не должен импортировать бизнес-логику: "
                        f"{source_top} -> {target_top}",
                    )
                )

            if source_top in business_modules and target_top in interface_modules:
                findings.append(
                    Finding(
                        "ARC004",
                        path,
                        line,
                        f"бизнес-правила не должны зависеть от интерфейса/API/фоновых задач: "
                        f"{source_top} -> {target_top}",
                    )
                )

    findings.extend(check_hh_imports(source_root))
    findings.extend(check_hh_external_imports(source_root))
    findings.extend(check_cycles(graph, source_root))
    return findings


def check_hh_imports(source_root: Path) -> list[Finding]:
    hh_root = source_root / "agents" / "hh"
    allowed = {
        "shared": set(),
        "vacancies": {"shared"},
        "classification": {"shared", "vacancies"},
        "reports": {"shared", "vacancies", "classification"},
        "search": {"shared", "vacancies", "classification", "reports"},
        "response": {"shared", "vacancies", "reports"},
    }
    findings: list[Finding] = []
    graph: dict[str, set[str]] = defaultdict(set)
    for path in hh_root.rglob("*.py"):
        source = path.relative_to(hh_root).parts[0]
        if source not in allowed:
            continue
        module = module_name_for_file(source_root, path)
        for imported, line in read_imports(path, module):
            parts = imported.split(".")
            if parts[:3] != ["src", "agents", "hh"] or len(parts) < 4:
                continue
            target = parts[3]
            if target == source:
                continue
            if target not in allowed[source]:
                findings.append(
                    Finding(
                        "ARC010",
                        path,
                        line,
                        f"HH dependency is not allowed: {source} -> {target}",
                    )
                )
            if target in allowed:
                graph[source].add(target)
                if len(parts) > 4 and (parts[4] != "public" or len(parts) != 5):
                    findings.append(
                        Finding(
                            "ARC011",
                            path,
                            line,
                            f"HH package internals imported across boundaries: {imported}",
                        )
                    )
                if len(parts) == 4:
                    findings.append(
                        Finding(
                            "ARC011",
                            path,
                            line,
                            f"HH package import must use public.py: {imported}",
                        )
                    )
    findings.extend(check_cycles(graph, hh_root))
    return findings


def check_hh_external_imports(source_root: Path) -> list[Finding]:
    """Внешний код обращается к HH через корень или явно открытый контракт."""
    hh_root = source_root / "agents" / "hh"
    paths = list(source_root.rglob("*.py")) + list((PROJECT_ROOT / "scripts").rglob("*.py"))
    findings: list[Finding] = []
    for path in paths:
        if path.is_relative_to(hh_root):
            continue
        module = module_name_for_file(source_root, path) if path.is_relative_to(source_root) else ""
        for imported, line in read_imports(path, module):
            if not imported or not imported.startswith("src.agents.hh."):
                continue
            parts = imported.split(".")
            if len(parts) == 5 and parts[4] == "public":
                continue
            if len(parts) == 4 and parts[3] in {"tool", "models", "response_questions"}:
                continue
            findings.append(
                Finding(
                    "ARC012",
                    path,
                    line,
                    f"HH external import must use public.py or root: {imported}",
                )
            )
    return findings


def check_filesystem(config: dict[str, Any]) -> list[Finding]:
    source_root = PROJECT_ROOT / config.get("source_root", "src")
    findings: list[Finding] = []

    for module, entries in config.get("required_entries", {}).items():
        module_root = source_root / module
        for entry in entries:
            if not (module_root / entry).exists():
                findings.append(
                    Finding(
                        "ARC007",
                        module_root,
                        1,
                        f"в модуле {module} нет обязательной сущности {entry}",
                    )
                )

    findings.extend(check_database_schema_sources(config))
    findings.extend(check_file_lengths(config))
    return findings


def check_database_schema_sources(config: dict[str, Any]) -> list[Finding]:
    source_root = PROJECT_ROOT / config.get("source_root", "src")
    configured_sources = config.get("database_schema_sources", [])
    allowed_sources = {(PROJECT_ROOT / source).resolve() for source in configured_sources}
    findings: list[Finding] = []

    if len(allowed_sources) != 1:
        findings.append(
            Finding(
                "ARC008",
                PYPROJECT_PATH,
                1,
                "для схемы базы должен быть ровно один источник правды в database_schema_sources",
            )
        )

    for source in allowed_sources:
        if not source.exists():
            findings.append(
                Finding("ARC008", PYPROJECT_PATH, 1, f"источник схемы базы не найден: {source}")
            )

    for path in source_root.rglob("*.py"):
        text = path.read_text(encoding="utf-8-sig")
        declares_schema = "__tablename__" in text or "mapped_column(" in text
        if declares_schema and path.resolve() not in allowed_sources:
            findings.append(
                Finding(
                    "ARC008",
                    path,
                    first_schema_line(text),
                    "SQLAlchemy-схема объявлена вне единственного источника правды",
                )
            )
    return findings


def check_file_lengths(config: dict[str, Any]) -> list[Finding]:
    max_lines = int(config.get("max_file_lines", 500))
    roots = ["src", "tests", "scripts", "alembic"]
    findings: list[Finding] = []
    for root_name in roots:
        root = PROJECT_ROOT / root_name
        if not root.exists():
            continue
        for path in root.rglob("*.py"):
            line_count = len(path.read_text(encoding="utf-8-sig").splitlines())
            if line_count > max_lines:
                findings.append(
                    Finding(
                        "ARC009",
                        path,
                        max_lines + 1,
                        f"в файле {line_count} строк, лимит {max_lines}",
                    )
                )
    return findings


def discover_src_modules(source_root: Path) -> set[str]:
    modules: set[str] = set()
    for path in source_root.iterdir():
        if path.name.startswith("__"):
            continue
        if path.is_dir() and (path / "__init__.py").exists():
            modules.add(path.name)
        elif path.suffix == ".py":
            modules.add(path.stem)
    return modules


def read_imports(path: Path, source_module: str) -> list[tuple[str, int]]:
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    imports: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend((alias.name, node.lineno) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = resolve_import_from(node, source_module)
            if module:
                imports.append((module, node.lineno))
    return imports


def resolve_import_from(node: ast.ImportFrom, source_module: str) -> str | None:
    if node.level == 0:
        return node.module

    parts = source_module.split(".")
    base = parts[: max(0, len(parts) - node.level)]
    if node.module:
        base.extend(node.module.split("."))
    return ".".join(base) if base else None


def module_name_for_file(source_root: Path, path: Path) -> str:
    rel = path.relative_to(source_root).with_suffix("")
    return "src." + ".".join(rel.parts)


def top_module_for_file(source_root: Path, path: Path) -> str:
    rel = path.relative_to(source_root)
    return rel.parts[0] if len(rel.parts) > 1 else rel.stem


def top_module_for_import(imported_module: str | None) -> str | None:
    if not imported_module or imported_module == "src" or not imported_module.startswith("src."):
        return None
    parts = imported_module.split(".")
    return parts[1] if len(parts) > 1 else None


def check_cycles(graph: dict[str, set[str]], source_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[str] = set()
    active: set[str] = set()
    stack: list[str] = []

    def visit(module: str) -> None:
        if module in active:
            cycle = stack[stack.index(module) :] + [module]
            findings.append(
                Finding(
                    "ARC006",
                    source_root / module,
                    1,
                    "циклическая зависимость: " + " -> ".join(cycle),
                )
            )
            return
        if module in seen:
            return
        seen.add(module)
        active.add(module)
        stack.append(module)
        for target in sorted(graph.get(module, set())):
            visit(target)
        stack.pop()
        active.remove(module)

    for module in sorted(graph):
        visit(module)
    return findings


def first_schema_line(text: str) -> int:
    for index, line in enumerate(text.splitlines(), start=1):
        if "__tablename__" in line or "mapped_column(" in line:
            return index
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
