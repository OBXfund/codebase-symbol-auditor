---
name: codebase-symbol-audit
description: "Use when auditing any project or repository for file-level ownership, symbols, usage signals, hidden or unsurfaced features, paid-gated capabilities, split targets, and safe removal candidates."
---

# Codebase Symbol Audit

Use this skill when a user wants a repo, folder, or file audited before refactoring, modularizing, deleting code, or deciding which hidden capabilities should become user-visible.

## What To Produce

Run the bundled script from the target project root unless the user asks for a different output location:

```bash
python3 <plugin-root>/scripts/audit_codebase_symbols.py \
  --root . \
  --output-dir . \
  --project-name "Project" \
  --product-standard "Keep code that supports the shipped product, tests, diagnostics, data safety, public APIs, system entry points, or developer workflow."
```

The script generates:

- `CODEBASE_SYMBOL_AUDIT.md`
- `CODEBASE_SYMBOL_INDEX.csv`
- `CODEBASE_VIABLE_HIDDEN_SYMBOLS.md`
- `CODEBASE_PRO_GATED_HIDDEN_SYMBOLS.md`
- `CODEBASE_REMOVE_CANDIDATES.md`

For a one-off exact token reference export, write it outside the repo:

```bash
python3 <plugin-root>/scripts/audit_codebase_symbols.py \
  --root . \
  --references /tmp/codebase_symbol_references.csv
```

## Audit Standard

Treat the generated labels as review signals, not final truth:

- `Surfaced`: reachable from a likely user-facing screen, command, route, app entry point, plugin surface, widget, extension, handler, or public interface.
- `Backend only`: valid support code with no direct UI requirement.
- `Viable but hidden`: useful-looking feature code without a clear surface.
- `Pro-gated but hidden`: paid, premium, subscription, or entitlement-related code without a clear paid surface.
- `Debug/test only`: tests, fixtures, debug tools, mocks, snapshots, and local diagnostics.
- `Remove candidate`: no obvious usage found by conservative token matching.

Do not delete code only because the audit says `Remove candidate`. First check framework entry points, serialization, plugin manifests, generated code, reflection, CLI commands, routes, scheduled jobs, tests, public APIs, and deployment config.

## Review Heuristics

For each hidden feature cluster, answer:

1. What user or operator job does this support?
2. Is there already a visible route, command, API, workflow, or entry point?
3. Should it be surfaced, merged into an existing surface, kept as backend support, debug-gated, or removed?
4. What tests or smoke checks prove the decision?

Prefer small, product-path refactors. Do not turn every hidden helper into a new screen or command.

## Language Support

The bundled parser is conservative and regex-based. It supports common declarations in:

- Swift
- Python
- JavaScript and TypeScript
- Java and Kotlin
- Go
- Rust
- C, C++, and Objective-C headers/sources
- Ruby

For languages or frameworks with generated entry points, supplement the report with manual checks and native tooling when available.
