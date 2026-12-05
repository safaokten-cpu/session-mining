---
name: session-mining
description: Analyze past Claude Code and opencode session logs to find wasted steps, repeated tool calls, tool errors, and token/cost hotspots. Use when the user asks why sessions feel slow or expensive, wants a retrospective, or wants to improve an agent workflow.
license: MIT
compatibility: opencode, claude-code
---

# session-mining

Turn old sessions into a short retrospective: where tokens went, which tool
calls repeated, and which sessions were expensive.

## When to use

- The user asks "why is this so slow/expensive?".
- You want to improve a workflow after a long debugging session.
- You need to justify a change (cache, script, hook) with numbers.

## Workflow

1. **Find the sources.** Defaults are `~/.claude/projects` (Claude Code
   JSONL) and `~/.local/share/opencode/opencode.db` (opencode SQLite). The
   script auto-detects each source.
2. **Run the report.**
   ```bash
   python3 scripts/parse_sessions.py
   ```
3. **Read the sections.** Repeated operations are wasted steps; error
   hotspots show flaky tools; the expensive list shows where to focus.
4. **Drill in.** Filter one session:
   ```bash
   python3 scripts/parse_sessions.py --session login
   ```
5. **Reveal inputs only when needed.** Previews are hidden by default to
   avoid leaking secrets:
   ```bash
   python3 scripts/parse_sessions.py --show-commands
   ```
6. **Export for other tools.**
   ```bash
   python3 scripts/parse_sessions.py --json > report.json
   ```

## Options

| Flag | Purpose |
|------|---------|
| `--source PATH` | File, directory, or `.db` (repeatable) |
| `--claude-dir PATH` | Claude projects directory |
| `--opencode-db PATH` | opencode SQLite database |
| `--session TEXT` | Filter by id/title substring |
| `--top N` | Rows per section (default 10) |
| `--show-commands` | Include tool input previews |
| `--json` | Machine-readable report |
| `--list` | List discovered sessions |

## Guardrails

- Read-only: the script opens the opencode database with `mode=ro` and never
  writes to session files.
- Previews are hidden by default; `--show-commands` may reveal paths, command
  text, or secrets. Only use it on trusted output.
- Do not paste raw reports with secrets into issues or chats.
- Token numbers come from the logs; treat missing or zero values as unknown,
  not as zero usage.
