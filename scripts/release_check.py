#!/usr/bin/env python3
"""Basic release checks for the Codebase Symbol Auditor marketplace repo."""

from __future__ import annotations

import json
import py_compile
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "codebase-symbol-auditor"
MARKETPLACE = ROOT / ".agents" / "plugins" / "marketplace.json"


def fail(message: str) -> None:
    print(f"release check failed: {message}", file=sys.stderr)
    raise SystemExit(1)


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        fail(f"{path.relative_to(ROOT)} is invalid JSON: {exc}")


def require_file(path: Path) -> None:
    if not path.is_file():
        fail(f"missing file: {path.relative_to(ROOT)}")


def main() -> int:
    required = [
        MARKETPLACE,
        PLUGIN / ".codex-plugin" / "plugin.json",
        PLUGIN / "README.md",
        PLUGIN / "LICENSE",
        PLUGIN / "skills" / "codebase-symbol-audit" / "SKILL.md",
        PLUGIN / "scripts" / "audit_codebase_symbols.py",
    ]
    for path in required:
        require_file(path)

    marketplace = load_json(MARKETPLACE)
    if marketplace.get("name") != "codebase-symbol-auditor-marketplace":
        fail("marketplace name must be codebase-symbol-auditor-marketplace")

    plugins = marketplace.get("plugins")
    if not isinstance(plugins, list) or len(plugins) != 1:
        fail("marketplace must expose exactly one plugin")

    entry = plugins[0]
    if entry.get("name") != "codebase-symbol-auditor":
        fail("marketplace plugin entry has the wrong name")

    source = entry.get("source")
    if not isinstance(source, dict) or source.get("path") != "./plugins/codebase-symbol-auditor":
        fail("marketplace source.path must point at ./plugins/codebase-symbol-auditor")

    manifest = load_json(PLUGIN / ".codex-plugin" / "plugin.json")
    if manifest.get("name") != "codebase-symbol-auditor":
        fail("plugin manifest has the wrong name")
    if manifest.get("skills") != "./skills/":
        fail("plugin manifest must expose ./skills/")

    py_compile.compile(str(PLUGIN / "scripts" / "audit_codebase_symbols.py"), doraise=True)
    print("release check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
