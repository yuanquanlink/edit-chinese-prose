# edit-chinese-prose (Human Writing Engine V3 RC7)

[中文说明](./README.zh-CN.md)

**Human Writing Engine `3.0.0-rc7`** — an AI Agent skill and offline Python review toolkit for natural Chinese writing, editing, de-AI-toning, semantic-integrity checks, and voice preservation.

> Version packaged from `HWE_V3_RC7_中文写作与审校(2).zip` (release candidate `3.0.0-rc7`).

## Overview

`edit-chinese-prose` helps agents and writers draft, polish, compress, rewrite, and audit Chinese text while protecting:

- **Author voice & stance** (no fabricated experiences, exaggerated tone, or mechanical symmetry)
- **Facts, numbers, qualifiers, and formatting**
- **Explicit edit boundaries** (audit-only vs. audit-then-edit vs. minimal polish vs. rewrite)
- **Multi-register guidance** (general, academic, business, finance, public, technical)

## Repository Structure

```text
.
├── SKILL.md                  # Core skill definition & editing protocol (HWE 3.0.0-rc7)
├── agents/
│   └── openai.yaml           # Agent metadata (ChatGPT / Codex / API / Atlas)
├── assets/
│   └── icon.svg              # Skill icon
├── examples/
│   └── voice-samples-template.json
├── references/               # 37 reference docs (protocols, registers, rule registry, provenance)
│   ├── 00-priority-and-execution.md ... 26-register.md
│   ├── registers/            # academic, business, finance, general, public, technical
│   ├── personal-style-profile.md
│   ├── rule-registry.yaml
│   ├── upstream-adoption-v1.3.md
│   └── upstream-sources.md
└── scripts/                  # 37 Python offline review & session tools
    ├── hwe.py                # Unified CLI entry point
    ├── semantic_gate.py
    ├── revision_session.py
    ├── task_router.py
    └── ...
```

## Quick Start

### Use as an Agent Skill

Point your skill-enabled agent (e.g., Codex / ChatGPT / compatible Agent frameworks) at this directory containing `SKILL.md` and `agents/openai.yaml`.

### Offline CLI (`scripts/hwe.py`)

Requires Python 3.

```bash
python scripts/hwe.py --help
```

Available subcommands (from `hwe.py --help`):

- **Routing & Planning**: `task-init`, `route`, `budget`, `plan`, `paragraphs`
- **Diagnostics & Review**: `scan`, `reading`, `claims`, `critical`, `semantic`, `review-check`, `review-complete`, `compare`, `deliver`, `continuity`, `voice-check`
- **Reversible Editing Sessions**: `session-init`, `session-commit`, `session-restore`, `session-inspect`, `session-review`, `session-deliver`, `session-task-update`, `feedback-add`

## Provenance & License Notice

See [`references/upstream-sources.md`](./references/upstream-sources.md) and [`references/upstream-adoption-v1.3.md`](./references/upstream-adoption-v1.3.md) for design references. As noted in `upstream-sources.md`, those references are architectural/design inspirations with independent implementations; exact upstream commit SHAs and license audits have **not** been finalized yet.

The repository itself is published under the [MIT License](./LICENSE).
