# Codebase Symbol Auditor Marketplace

Public Codex marketplace repository for the Codebase Symbol Auditor plugin.

## Quick Install

```bash
codex plugin marketplace add https://github.com/OBXfund/codebase-symbol-auditor.git --ref main
codex plugin add codebase-symbol-auditor@codebase-symbol-auditor-marketplace
```

After installing, start a new Codex thread and ask:

```text
@codebase-symbol-auditor Audit this repo for hidden features and removal candidates.
```

## What It Does

Codebase Symbol Auditor inventories project files and declarations, estimates conservative usage signals, highlights hidden or unsurfaced feature clusters, flags paid-gated-but-hidden capabilities, and lists removal candidates that need manual review before deletion.

The plugin generates:

- `CODEBASE_SYMBOL_AUDIT.md`
- `CODEBASE_SYMBOL_INDEX.csv`
- `CODEBASE_VIABLE_HIDDEN_SYMBOLS.md`
- `CODEBASE_PRO_GATED_HIDDEN_SYMBOLS.md`
- `CODEBASE_REMOVE_CANDIDATES.md`

## Repository Layout

```text
.agents/plugins/marketplace.json
plugins/codebase-symbol-auditor/.codex-plugin/plugin.json
plugins/codebase-symbol-auditor/skills/codebase-symbol-audit/SKILL.md
plugins/codebase-symbol-auditor/scripts/audit_codebase_symbols.py
```

## Verify Before Release

```bash
python3 scripts/release_check.py
```

## License

MIT. See `plugins/codebase-symbol-auditor/LICENSE`.
