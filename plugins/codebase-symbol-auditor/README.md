# Codebase Symbol Auditor

Codebase Symbol Auditor is a public-ready Codex plugin for auditing any repository before refactoring. It inventories files and symbols, estimates usage signals, highlights hidden feature clusters, identifies paid-gated-but-hidden capabilities, and lists conservative removal candidates.

The plugin is intentionally language-agnostic and project-agnostic. It does not require project-specific naming, paths, or private data.

## Outputs

Running the audit script generates:

- `CODEBASE_SYMBOL_AUDIT.md`
- `CODEBASE_SYMBOL_INDEX.csv`
- `CODEBASE_VIABLE_HIDDEN_SYMBOLS.md`
- `CODEBASE_PRO_GATED_HIDDEN_SYMBOLS.md`
- `CODEBASE_REMOVE_CANDIDATES.md`

## Quick Start

From any target project:

```bash
python3 /path/to/codebase-symbol-auditor/scripts/audit_codebase_symbols.py \
  --root . \
  --output-dir . \
  --project-name "My Project" \
  --product-standard "Keep code that supports the shipped product, tests, diagnostics, data safety, public APIs, system entry points, or developer workflow."
```

To generate an exact token-reference export, write it outside the repo because it can be large:

```bash
python3 /path/to/codebase-symbol-auditor/scripts/audit_codebase_symbols.py \
  --root . \
  --references /tmp/codebase_symbol_references.csv
```

## Safety Notes

- Usage counts are conservative token matches, not compiler-verified call graphs.
- `Remove candidate` means "verify manually before deleting."
- Protect framework entry points, public APIs, generated code, serialization keys, plugin manifests, routes, scheduled jobs, commands, tests, and deployment configuration.
- Hidden features should be surfaced only when they support a real user, operator, or developer workflow.

## License

MIT
