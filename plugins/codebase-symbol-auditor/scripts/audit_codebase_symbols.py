#!/usr/bin/env python3
"""Generate project-agnostic symbol usage and hidden-feature audit reports.

The parser is deliberately conservative. It uses language-aware regular
expressions and token matching so it can run in any repo without dependency
setup. Treat output as an audit starting point, not a compiler-grade call graph.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


DEFAULT_EXCLUDED_PARTS = {
    ".build",
    ".cache",
    ".dart_tool",
    ".git",
    ".gradle",
    ".next",
    ".nuxt",
    ".pytest_cache",
    ".ruff_cache",
    ".swiftpm",
    ".terraform",
    ".venv",
    "Build",
    "DerivedData",
    "__pycache__",
    "bin",
    "build",
    "coverage",
    "dist",
    "node_modules",
    "out",
    "target",
    "vendor",
}

SUPPORTED_EXTENSIONS = {
    ".c",
    ".cc",
    ".cpp",
    ".cs",
    ".go",
    ".h",
    ".hpp",
    ".java",
    ".js",
    ".jsx",
    ".kt",
    ".kts",
    ".m",
    ".mm",
    ".py",
    ".rb",
    ".rs",
    ".swift",
    ".ts",
    ".tsx",
}

COMMON_LOW_CONFIDENCE_NAMES = {
    "body",
    "children",
    "content",
    "data",
    "date",
    "description",
    "detail",
    "error",
    "handler",
    "id",
    "image",
    "item",
    "items",
    "label",
    "name",
    "props",
    "result",
    "results",
    "state",
    "text",
    "title",
    "type",
    "url",
    "value",
    "view",
}

SURFACE_MARKERS = (
    "Activity",
    "App",
    "Button",
    "Card",
    "Cli",
    "CLI",
    "Command",
    "Component",
    "Controller",
    "Dialog",
    "Endpoint",
    "Handler",
    "Intent",
    "Job",
    "Page",
    "Panel",
    "Presenter",
    "Resolver",
    "Route",
    "Screen",
    "Servlet",
    "Task",
    "View",
    "Widget",
    "Window",
)

BACKEND_MARKERS = (
    "Adapter",
    "Cache",
    "Client",
    "Codec",
    "Config",
    "Configuration",
    "Connector",
    "Database",
    "Decoder",
    "Encoder",
    "Engine",
    "Formatter",
    "Gateway",
    "Index",
    "Manager",
    "Mapper",
    "Model",
    "Parser",
    "Policy",
    "Provider",
    "Repository",
    "Schema",
    "Service",
    "Store",
    "Strategy",
    "Transformer",
    "Validator",
)

PAID_MARKERS = (
    "Billing",
    "Entitlement",
    "Iap",
    "IAP",
    "Paid",
    "Paywall",
    "Premium",
    "Pro",
    "Purchase",
    "Subscription",
    "Trial",
    "Upgrade",
)

TEST_MARKERS = (
    "__tests__",
    "fixture",
    "fixtures",
    "mock",
    "mocks",
    "preview",
    "spec",
    "test",
    "tests",
)

TOKEN_RE = re.compile(r"\b[A-Za-z_]\w*\b")
STRING_RE = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')


@dataclass
class Symbol:
    file: str
    line: int
    language: str
    kind: str
    name: str
    qualified_name: str
    parent: str = ""
    access: str = ""
    signature: str = ""
    feature_area: str = ""
    surface_status: str = ""
    decision: str = ""
    recommended_action: str = ""
    usage_count: int = 0
    usage_confidence: str = "medium"
    usage_sites: list[str] = field(default_factory=list)
    raw_usage_sites: list[tuple[str, int]] = field(default_factory=list)


def rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def strip_comments_and_strings(line: str, extension: str) -> str:
    line = STRING_RE.sub('""', line)
    if extension in {".py", ".rb"}:
        return line.split("#", 1)[0]
    if "//" in line:
        line = line.split("//", 1)[0]
    return line


def infer_language(path: Path) -> str:
    extension = path.suffix.lower()
    return {
        ".c": "C/C++",
        ".cc": "C/C++",
        ".cpp": "C/C++",
        ".cs": "C#",
        ".go": "Go",
        ".h": "C/C++",
        ".hpp": "C/C++",
        ".java": "Java",
        ".js": "JavaScript",
        ".jsx": "JavaScript",
        ".kt": "Kotlin",
        ".kts": "Kotlin",
        ".m": "Objective-C",
        ".mm": "Objective-C++",
        ".py": "Python",
        ".rb": "Ruby",
        ".rs": "Rust",
        ".swift": "Swift",
        ".ts": "TypeScript",
        ".tsx": "TypeScript",
    }.get(extension, "Unknown")


def source_files(root: Path, include_extensions: set[str], excluded_parts: set[str]) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in excluded_parts for part in path.parts):
            continue
        if path.suffix.lower() not in include_extensions:
            continue
        files.append(path)
    return sorted(files, key=lambda item: rel(root, item))


def language_patterns(extension: str) -> list[tuple[str, re.Pattern[str]]]:
    if extension == ".swift":
        prefix = r"(?:(?:public|open|internal|private|fileprivate|static|class|final|mutating|nonmutating|override|required|convenience|nonisolated|indirect|lazy|weak|unowned|@[A-Za-z_][\w.]*(?:\([^)]*\))?)\s+)*"
        return [
            ("type", re.compile(rf"^\s*(?P<access>{prefix})(?P<kind>struct|class|enum|protocol|actor)\s+(?P<name>[A-Za-z_]\w*)")),
            ("extension", re.compile(rf"^\s*(?P<access>{prefix})extension\s+(?P<name>[A-Za-z_][\w.]*)")),
            ("func", re.compile(rf"^\s*(?P<access>{prefix})func\s+(?P<name>`?[A-Za-z_]\w*`?)")),
            ("property", re.compile(rf"^\s*(?P<access>{prefix})(?:var|let)\s+(?P<name>`?[A-Za-z_]\w*`?)\b")),
            ("case", re.compile(r"^\s*case\s+(?P<name>[A-Za-z_]\w*)")),
        ]
    if extension == ".py":
        return [
            ("class", re.compile(r"^\s*class\s+(?P<name>[A-Za-z_]\w*)")),
            ("func", re.compile(r"^\s*(?:async\s+)?def\s+(?P<name>[A-Za-z_]\w*)")),
        ]
    if extension in {".js", ".jsx", ".ts", ".tsx"}:
        return [
            ("class", re.compile(r"^\s*(?:export\s+default\s+|export\s+)?class\s+(?P<name>[A-Za-z_]\w*)")),
            ("interface", re.compile(r"^\s*(?:export\s+)?interface\s+(?P<name>[A-Za-z_]\w*)")),
            ("type", re.compile(r"^\s*(?:export\s+)?type\s+(?P<name>[A-Za-z_]\w*)\s*=")),
            ("enum", re.compile(r"^\s*(?:export\s+)?enum\s+(?P<name>[A-Za-z_]\w*)")),
            ("func", re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+(?P<name>[A-Za-z_]\w*)")),
            ("func", re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+(?P<name>[A-Za-z_]\w*)\s*=\s*(?:async\s*)?\(")),
            ("component", re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+(?P<name>[A-Z][A-Za-z_0-9]*)\s*=")),
        ]
    if extension in {".java", ".kt", ".kts", ".cs"}:
        return [
            ("type", re.compile(r"^\s*(?:public|private|protected|internal|open|final|sealed|abstract|data|static|partial|\s)*\s*(?P<kind>class|interface|enum|object|record|struct)\s+(?P<name>[A-Za-z_]\w*)")),
            ("func", re.compile(r"^\s*(?:public|private|protected|internal|open|final|override|static|suspend|\s)*\s*(?:fun|void|[A-Za-z_][\w<>, ?\[\]]+)\s+(?P<name>[A-Za-z_]\w*)\s*\(")),
        ]
    if extension == ".go":
        return [
            ("type", re.compile(r"^\s*type\s+(?P<name>[A-Za-z_]\w*)\s+(?:struct|interface|func|map|\[)")),
            ("func", re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?(?P<name>[A-Za-z_]\w*)\s*\(")),
        ]
    if extension == ".rs":
        return [
            ("type", re.compile(r"^\s*(?:pub\s+)?(?:struct|enum|trait)\s+(?P<name>[A-Za-z_]\w*)")),
            ("impl", re.compile(r"^\s*(?:pub\s+)?impl(?:\s*<[^>]+>)?\s+(?P<name>[A-Za-z_][\w:<>]*)")),
            ("func", re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+(?P<name>[A-Za-z_]\w*)")),
        ]
    if extension == ".rb":
        return [
            ("class", re.compile(r"^\s*class\s+(?P<name>[A-Za-z_:]\w*)")),
            ("module", re.compile(r"^\s*module\s+(?P<name>[A-Za-z_:]\w*)")),
            ("func", re.compile(r"^\s*def\s+(?P<name>[A-Za-z_]\w*[!?=]?)")),
        ]
    return [
        ("type", re.compile(r"^\s*(?:typedef\s+)?(?:struct|enum|class)\s+(?P<name>[A-Za-z_]\w*)")),
        ("func", re.compile(r"^\s*(?:[A-Za-z_][\w:*&<>,\s]+)\s+(?P<name>[A-Za-z_]\w*)\s*\([^;]*\)\s*(?:\{|$)")),
    ]


def access_from_signature(signature: str) -> str:
    for access in ("public", "open", "private", "protected", "fileprivate", "internal"):
        if re.search(rf"\b{access}\b", signature):
            return access
    if signature.lstrip().startswith("_"):
        return "private"
    return "default"


def parse_symbols(root: Path, files: Iterable[Path]) -> list[Symbol]:
    symbols: list[Symbol] = []
    for path in files:
        extension = path.suffix.lower()
        language = infer_language(path)
        patterns = language_patterns(extension)
        parent_stack: list[tuple[int, str]] = []
        for line_number, raw_line in enumerate(path.read_text(errors="ignore").splitlines(), start=1):
            stripped = strip_comments_and_strings(raw_line, extension)
            indent = len(raw_line) - len(raw_line.lstrip(" "))
            while parent_stack and indent <= parent_stack[-1][0] and extension in {".py", ".rb"}:
                parent_stack.pop()
            parent = parent_stack[-1][1] if parent_stack else ""
            for default_kind, pattern in patterns:
                match = pattern.match(stripped)
                if not match:
                    continue
                name = match.groupdict().get("name", "").strip("`")
                if not name:
                    continue
                kind = match.groupdict().get("kind") or default_kind
                qualified_name = f"{parent}.{name}" if parent and kind in {"func", "property", "case"} else name
                symbol = Symbol(
                    file=rel(root, path),
                    line=line_number,
                    language=language,
                    kind=kind,
                    name=name.split(".")[-1],
                    qualified_name=qualified_name,
                    parent=parent,
                    access=access_from_signature(stripped),
                    signature=raw_line.strip(),
                )
                symbols.append(symbol)
                if kind in {"class", "struct", "enum", "protocol", "actor", "interface", "object", "record", "module", "type"}:
                    parent_stack.append((indent, name))
                break
    return symbols


def token_index(root: Path, files: Iterable[Path], names: set[str]) -> dict[str, list[tuple[str, int]]]:
    index: dict[str, list[tuple[str, int]]] = defaultdict(list)
    if not names:
        return index
    for path in files:
        extension = path.suffix.lower()
        relative = rel(root, path)
        for line_number, line in enumerate(path.read_text(errors="ignore").splitlines(), start=1):
            searchable = strip_comments_and_strings(line, extension)
            for token in TOKEN_RE.findall(searchable):
                if token in names:
                    index[token].append((relative, line_number))
    return index


def is_test_or_debug(path: str) -> bool:
    lowered_parts = [part.lower() for part in Path(path).parts]
    stem = Path(path).stem.lower()
    return any(marker in lowered_parts or marker in stem for marker in TEST_MARKERS)


def is_surface_name(name: str, path: str) -> bool:
    joined = f"{name} {Path(path).stem}"
    return any(marker in joined for marker in SURFACE_MARKERS)


def is_backend_name(name: str, path: str) -> bool:
    joined = f"{name} {Path(path).stem}"
    return any(marker in joined for marker in BACKEND_MARKERS)


def is_paid_name(name: str, path: str) -> bool:
    joined = f"{name} {Path(path).stem}"
    return any(marker in joined for marker in PAID_MARKERS)


def usage_confidence(name: str, usage_count: int) -> str:
    if name in COMMON_LOW_CONFIDENCE_NAMES or usage_count > 250:
        return "low"
    if name[:1].isupper() and usage_count <= 250:
        return "high"
    if usage_count <= 50:
        return "medium"
    return "low"


def feature_area(symbol: Symbol) -> str:
    path = symbol.file.lower()
    if is_test_or_debug(symbol.file):
        return "Diagnostics and Tests"
    if any(part in path for part in ("/ui/", "/views/", "/screens/", "/pages/", "/components/")) or is_surface_name(symbol.name, symbol.file):
        return "User or System Surface"
    if is_paid_name(symbol.name, symbol.file):
        return "Paid or Entitlement"
    if any(part in path for part in ("/api/", "/server/", "/routes/", "/controllers/")):
        return "API and Routing"
    if any(part in path for part in ("/models/", "/schemas/", "/entities/")):
        return "Models and Data"
    if is_backend_name(symbol.name, symbol.file):
        return "Support and Services"
    return "Unassigned"


def classify_symbols(root: Path, symbols: list[Symbol], files: list[Path]) -> None:
    names = {symbol.name for symbol in symbols if symbol.name}
    references = token_index(root, files, names)
    surfaced_files = {rel(root, path) for path in files if is_surface_name(path.stem, rel(root, path))}
    for symbol in symbols:
        raw_sites = [
            (path, line)
            for path, line in references.get(symbol.name, [])
            if not (path == symbol.file and line == symbol.line)
        ]
        symbol.raw_usage_sites = raw_sites
        symbol.usage_count = len(raw_sites)
        symbol.usage_confidence = usage_confidence(symbol.name, symbol.usage_count)
        symbol.usage_sites = [f"{path}:{line}" for path, line in raw_sites[:12]]
        symbol.feature_area = feature_area(symbol)

        reference_files = {path for path, _ in raw_sites}
        if is_test_or_debug(symbol.file):
            symbol.surface_status = "Debug/test only"
            symbol.decision = "Debug/test only"
            symbol.recommended_action = "Keep for verification or diagnostics; keep out of product paths."
        elif is_surface_name(symbol.name, symbol.file) or symbol.file in surfaced_files or bool(reference_files & surfaced_files):
            symbol.surface_status = "Surfaced"
            symbol.decision = "Keep"
            symbol.recommended_action = "Keep if the owning screen, command, route, or entry point remains in scope."
        elif is_paid_name(symbol.name, symbol.file):
            symbol.surface_status = "Pro-gated but hidden"
            symbol.decision = "Contain"
            symbol.recommended_action = "Surface in the paid workflow, merge into an existing paid surface, or remove."
        elif is_backend_name(symbol.name, symbol.file):
            symbol.surface_status = "Backend only"
            symbol.decision = "Keep"
            symbol.recommended_action = "Keep as support only if a surfaced workflow or public API depends on it."
        elif symbol.usage_count == 0 and symbol.access not in {"public", "open"}:
            symbol.surface_status = "Remove candidate"
            symbol.decision = "Remove candidate"
            symbol.recommended_action = "Manually verify framework entry points before removing."
        else:
            symbol.surface_status = "Viable but hidden"
            symbol.decision = "Contain"
            symbol.recommended_action = "Surface through an existing workflow, keep as support, or remove later."


def line_counts(files: Iterable[Path], root: Path) -> dict[str, int]:
    return {rel(root, path): len(path.read_text(errors="ignore").splitlines()) for path in files}


def write_symbol_index(path: Path, symbols: list[Symbol]) -> None:
    fieldnames = [
        "symbol_id",
        "file",
        "line",
        "language",
        "kind",
        "name",
        "qualified_name",
        "parent",
        "access",
        "feature_area",
        "surface_status",
        "decision",
        "recommended_action",
        "usage_count",
        "usage_confidence",
        "usage_sites",
        "signature",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for index, symbol in enumerate(symbols, start=1):
            writer.writerow(
                {
                    "symbol_id": f"S{index:05d}",
                    "file": symbol.file,
                    "line": symbol.line,
                    "language": symbol.language,
                    "kind": symbol.kind,
                    "name": symbol.name,
                    "qualified_name": symbol.qualified_name,
                    "parent": symbol.parent,
                    "access": symbol.access,
                    "feature_area": symbol.feature_area,
                    "surface_status": symbol.surface_status,
                    "decision": symbol.decision,
                    "recommended_action": symbol.recommended_action,
                    "usage_count": symbol.usage_count,
                    "usage_confidence": symbol.usage_confidence,
                    "usage_sites": "; ".join(symbol.usage_sites),
                    "signature": symbol.signature,
                }
            )


def escape_table(value: object) -> str:
    text = str(value).replace("\n", " ").strip().replace("|", "\\|")
    return text or "-"


def file_answer(path: str, symbols: list[Symbol], lines: int, max_lines: int) -> tuple[str, str]:
    decisions = Counter(symbol.decision for symbol in symbols)
    surfaces = Counter(symbol.surface_status for symbol in symbols)
    if not symbols:
        return "No symbols found", "No declarations were indexed in this file."
    if surfaces.get("Debug/test only", 0) == len(symbols):
        return "Debug/test only", "Keep for verification or diagnostics only."
    if decisions.get("Remove candidate", 0) == len(symbols):
        return "Remove candidate", "No obvious usage was found; manually verify before deletion."
    if lines > max_lines:
        return "Split", "Necessary code may exist here, but the file is large enough to block modular work."
    if surfaces.get("Viable but hidden", 0) or surfaces.get("Pro-gated but hidden", 0):
        return "Keep + surface/contain", "Some symbols appear useful but lack a clear user, command, or system surface."
    return "Keep", "Symbols appear connected to surfaced or support paths."


def focused_symbols(symbols: list[Symbol], mode: str) -> list[Symbol]:
    if mode == "viable":
        return [symbol for symbol in symbols if symbol.surface_status == "Viable but hidden"]
    if mode == "paid":
        return [symbol for symbol in symbols if symbol.surface_status == "Pro-gated but hidden"]
    if mode == "remove":
        return [symbol for symbol in symbols if symbol.decision == "Remove candidate"]
    raise ValueError(mode)


def markdown_table_for_symbols(symbols: list[Symbol]) -> list[str]:
    lines = [
        "| Line | Kind | Symbol | Surface | Decision | Uses | Confidence | Sample usage sites | Action |",
        "| ---: | --- | --- | --- | --- | ---: | --- | --- | --- |",
    ]
    for symbol in symbols:
        lines.append(
            "| "
            + " | ".join(
                escape_table(value)
                for value in (
                    symbol.line,
                    symbol.kind,
                    symbol.qualified_name,
                    symbol.surface_status,
                    symbol.decision,
                    symbol.usage_count,
                    symbol.usage_confidence,
                    "; ".join(symbol.usage_sites[:4]),
                    symbol.recommended_action,
                )
            )
            + " |"
        )
    return lines


def focused_markdown(title: str, symbols: list[Symbol], generated_at: str, rule: str) -> str:
    by_file: dict[str, list[Symbol]] = defaultdict(list)
    for symbol in symbols:
        by_file[symbol.file].append(symbol)
    lines = [
        f"# {title}",
        "",
        f"Generated: {generated_at}",
        "",
        "## Scope",
        "",
        f"- Symbols in this bucket: {len(symbols)}",
        f"- Files represented: {len(by_file)}",
        f"- Selection rule: `{rule}`",
        "- Usage counts are conservative token matches. Treat low usage as a review signal, not deletion proof.",
        "",
        "## File Clusters",
        "",
        "| File | Symbols | Feature area | Recommended action |",
        "| --- | ---: | --- | --- |",
    ]
    for path, items in sorted(by_file.items(), key=lambda item: (-len(item[1]), item[0])):
        area = Counter(symbol.feature_area for symbol in items).most_common(1)[0][0]
        action = "Verify manually before removing." if rule == "decision == Remove candidate" else "Surface, merge, keep as support, or remove."
        lines.append(f"| {escape_table(path)} | {len(items)} | {escape_table(area)} | {escape_table(action)} |")
    lines.extend(["", "## Symbols", ""])
    for path, items in sorted(by_file.items()):
        lines.extend([f"### {path}", ""])
        lines.extend(markdown_table_for_symbols(items))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def full_markdown(
    *,
    project_name: str,
    product_standard: str,
    files: list[Path],
    root: Path,
    symbols: list[Symbol],
    counts_by_file: dict[str, int],
    max_lines: int,
) -> str:
    generated_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    by_file: dict[str, list[Symbol]] = defaultdict(list)
    for symbol in symbols:
        by_file[symbol.file].append(symbol)
    file_paths = [rel(root, path) for path in files]
    status_counts = Counter(symbol.surface_status for symbol in symbols)
    decision_counts = Counter(symbol.decision for symbol in symbols)
    language_counts = Counter(symbol.language for symbol in symbols)

    lines = [
        f"# {project_name} Symbol Usage, Necessity, and Hidden Feature Audit",
        "",
        f"Generated: {generated_at}",
        "",
        "## Scope",
        "",
        f"- Files scanned: {len(files)}",
        f"- Lines scanned: {sum(counts_by_file.values()):,}",
        f"- Symbols indexed: {len(symbols):,}",
        f"- Product standard: {product_standard}",
        "- Parser type: dependency-free, regex-based, conservative.",
        "",
        "## Summary Counts",
        "",
        "| Category | Count |",
        "| --- | ---: |",
    ]
    for language, count in sorted(language_counts.items()):
        lines.append(f"| {escape_table(language)} symbols | {count} |")
    for status, count in sorted(status_counts.items()):
        lines.append(f"| {escape_table(status)} symbols | {count} |")
    for decision, count in sorted(decision_counts.items()):
        lines.append(f"| {escape_table(decision)} decisions | {count} |")

    lines.extend(
        [
            "",
            "## Largest Files",
            "",
            "| File | Lines | Symbols | Answer |",
            "| --- | ---: | ---: | --- |",
        ]
    )
    for path in sorted(file_paths, key=lambda item: counts_by_file[item], reverse=True)[:30]:
        answer, _ = file_answer(path, by_file.get(path, []), counts_by_file[path], max_lines)
        lines.append(f"| {escape_table(path)} | {counts_by_file[path]} | {len(by_file.get(path, []))} | {escape_table(answer)} |")

    lines.extend(["", "## File-by-File Symbol Inventory", ""])
    for path in file_paths:
        file_symbols = by_file.get(path, [])
        answer, rationale = file_answer(path, file_symbols, counts_by_file[path], max_lines)
        lines.extend(
            [
                f"### {path}",
                "",
                f"- Lines: {counts_by_file[path]}",
                f"- Symbols: {len(file_symbols)}",
                f"- File answer: {answer}",
                f"- Rationale: {rationale}",
                "",
            ]
        )
        if file_symbols:
            lines.extend(markdown_table_for_symbols(file_symbols))
        else:
            lines.append("No declarations indexed in this file.")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_reference_csv(path: Path, symbols: list[Symbol]) -> int:
    fieldnames = [
        "symbol_id",
        "qualified_name",
        "name",
        "kind",
        "definition_file",
        "definition_line",
        "usage_file",
        "usage_line",
        "usage_confidence",
    ]
    row_count = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for index, symbol in enumerate(symbols, start=1):
            symbol_id = f"S{index:05d}"
            for usage_file, usage_line in symbol.raw_usage_sites:
                writer.writerow(
                    {
                        "symbol_id": symbol_id,
                        "qualified_name": symbol.qualified_name,
                        "name": symbol.name,
                        "kind": symbol.kind,
                        "definition_file": symbol.file,
                        "definition_line": symbol.line,
                        "usage_file": usage_file,
                        "usage_line": usage_line,
                        "usage_confidence": symbol.usage_confidence,
                    }
                )
                row_count += 1
    return row_count


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate codebase symbol and hidden-feature audit reports.")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Project root to scan.")
    parser.add_argument("--output-dir", type=Path, default=None, help="Directory for audit outputs. Defaults to root.")
    parser.add_argument("--project-name", default="Codebase", help="Project name used in report titles.")
    parser.add_argument(
        "--product-standard",
        default="Keep code that supports the shipped product, tests, diagnostics, data safety, public APIs, system entry points, or developer workflow.",
        help="Project-specific necessity standard to print in the audit.",
    )
    parser.add_argument("--max-file-lines", type=int, default=2000, help="Line count threshold for split recommendations.")
    parser.add_argument(
        "--extensions",
        default=",".join(sorted(SUPPORTED_EXTENSIONS)),
        help="Comma-separated file extensions to scan.",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Additional path part to exclude. Can be passed multiple times.",
    )
    parser.add_argument(
        "--references",
        type=Path,
        help="Optional exhaustive token-reference CSV. Prefer /tmp because this can be large.",
    )
    parser.add_argument("--check", action="store_true", help="Validate generated output counts.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = args.root.expanduser().resolve()
    output_dir = (args.output_dir or root).expanduser().resolve()
    include_extensions = {extension if extension.startswith(".") else f".{extension}" for extension in args.extensions.split(",") if extension.strip()}
    excluded_parts = set(DEFAULT_EXCLUDED_PARTS) | set(args.exclude)
    files = source_files(root, include_extensions, excluded_parts)
    symbols = parse_symbols(root, files)
    classify_symbols(root, symbols, files)
    counts_by_file = line_counts(files, root)
    output_dir.mkdir(parents=True, exist_ok=True)

    generated_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    main_markdown = output_dir / "CODEBASE_SYMBOL_AUDIT.md"
    index_csv = output_dir / "CODEBASE_SYMBOL_INDEX.csv"
    viable_markdown = output_dir / "CODEBASE_VIABLE_HIDDEN_SYMBOLS.md"
    paid_markdown = output_dir / "CODEBASE_PRO_GATED_HIDDEN_SYMBOLS.md"
    remove_markdown = output_dir / "CODEBASE_REMOVE_CANDIDATES.md"

    main_markdown.write_text(
        full_markdown(
            project_name=args.project_name,
            product_standard=args.product_standard,
            files=files,
            root=root,
            symbols=symbols,
            counts_by_file=counts_by_file,
            max_lines=args.max_file_lines,
        ),
        encoding="utf-8",
    )
    write_symbol_index(index_csv, symbols)
    viable_symbols = focused_symbols(symbols, "viable")
    paid_symbols = focused_symbols(symbols, "paid")
    remove_symbols = focused_symbols(symbols, "remove")
    viable_markdown.write_text(
        focused_markdown("Viable But Hidden Symbols", viable_symbols, generated_at, "surface_status == Viable but hidden"),
        encoding="utf-8",
    )
    paid_markdown.write_text(
        focused_markdown("Pro-Gated But Hidden Symbols", paid_symbols, generated_at, "surface_status == Pro-gated but hidden"),
        encoding="utf-8",
    )
    remove_markdown.write_text(
        focused_markdown("Remove Candidate Symbols", remove_symbols, generated_at, "decision == Remove candidate"),
        encoding="utf-8",
    )

    reference_count = write_reference_csv(args.references, symbols) if args.references else None

    failures: list[str] = []
    if args.check:
        with index_csv.open(newline="", encoding="utf-8") as handle:
            row_count = sum(1 for _ in csv.DictReader(handle))
        if row_count != len(symbols):
            failures.append(f"CSV row count {row_count} does not match symbol count {len(symbols)}")
        for path, expected in (
            (main_markdown, f"- Symbols indexed: {len(symbols):,}"),
            (viable_markdown, f"- Symbols in this bucket: {len(viable_symbols)}"),
            (paid_markdown, f"- Symbols in this bucket: {len(paid_symbols)}"),
            (remove_markdown, f"- Symbols in this bucket: {len(remove_symbols)}"),
        ):
            text = path.read_text(encoding="utf-8")
            if expected not in text:
                failures.append(f"{path.name} failed count validation")

    print(f"Scanned {len(files)} source files")
    print(f"Indexed {len(symbols)} symbols")
    print(f"Wrote {main_markdown}")
    print(f"Wrote {index_csv}")
    print(f"Wrote {viable_markdown} ({len(viable_symbols)} symbols)")
    print(f"Wrote {paid_markdown} ({len(paid_symbols)} symbols)")
    print(f"Wrote {remove_markdown} ({len(remove_symbols)} symbols)")
    if reference_count is not None:
        print(f"Wrote {args.references} ({reference_count} token reference rows)")
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1
    if args.check:
        print("Validation passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
