# session-mining

Turn past agent sessions into a short retrospective: wasted steps, errors, and token/cost hotspots.

> **Türkçe özet:** Claude Code ve opencode oturum kayıtlarını okur; tekrar eden
> araç çağrılarını (boşa adım), hataları ve en pahalı oturumları raporlar.
> Varsayılan olarak mesaj içeriğini gizler, sadece sayıları gösterir. Kaynaklara
> **yazmaz**, sadece okur.

## What it does

Long sessions hide their cost: the same file read five times, a failing command
retried, a huge context carried along. `session-mining` reads the logs you
already have and answers:

- Which tools are called the most?
- Which operations repeat (wasted steps)?
- Which sessions have the most tool errors?
- Where did the tokens and money go?

## Sources

| Source | Location | Format |
|--------|----------|--------|
| Claude Code | `~/.claude/projects/**/*.jsonl` | JSON Lines |
| opencode | `~/.local/share/opencode/opencode.db` | SQLite |

Both are read-only and auto-detected. Point at a specific file, directory, or
database with `--source`.

## Demo

```bash
python3 scripts/parse_sessions.py --source examples/claude-sample.jsonl --show-commands
python3 examples/make_sample_db.py
python3 scripts/parse_sessions.py --source examples/opencode-sample.db --show-commands
```

```
session-mining 1.0.0
Sessions: 1   User: 1   Assistant: 4   Tool calls: 3   Tool errors: 1
Tokens: in 5.7K  out 270  cache-read 800  cache-write 0

Top tools
  Read             2
  Bash             1

Repeated operations (wasted steps)
  1 repeated call(s) that could be cached or avoided
  x2   Read src/app.py  <- /home/dev/demo-app

Error hotspots
  1    /home/dev/demo-app [claude]
...
```

## Requirements

- Python 3.8+ (standard library only; `sqlite3` is bundled)
- [opencode](https://opencode.ai) or [Claude Code](https://code.claude.com) for
  the skill form (the script also runs on its own)

## Install

```bash
# Personal: available in every project
mkdir -p ~/.claude/skills
cp -r session-mining ~/.claude/skills/

# Or project-local
mkdir -p .claude/skills
cp -r session-mining .claude/skills/
```

Both tools read `.claude/skills/` (`~/.claude/skills/` for personal use).
opencode also reads `.opencode/skills/` and `.agents/skills/`.

## Usage

### As a skill

- **Claude Code:** `/session-mining` (or let Claude invoke it automatically)
- **opencode:** `@session-mining` (or let the agent load it)

Then ask: *"Look at my recent sessions and tell me where I waste the most
steps."*

### As a script

```bash
# Default sources (~/.claude/projects and the opencode db)
python3 scripts/parse_sessions.py

# One source, one session, with input previews
python3 scripts/parse_sessions.py --source examples/claude-sample.jsonl --session demo --show-commands

# Machine-readable report
python3 scripts/parse_sessions.py --json > report.json

# List what was found
python3 scripts/parse_sessions.py --list
```

## Options

| Flag | Purpose |
|------|---------|
| `--source PATH` | File, directory, or `.db` (repeatable) |
| `--claude-dir PATH` | Claude projects directory |
| `--opencode-db PATH` | opencode SQLite database |
| `--session TEXT` | Filter by id/title substring |
| `--top N` | Rows per section (default `10`) |
| `--show-commands` | Include tool input previews |
| `--json` | Machine-readable report |
| `--list` | List discovered sessions |
| `--no-color` | Disable colored output |

## How it works

1. Discover sources (Claude JSONL files and/or the opencode SQLite DB).
2. Parse messages and tool calls into per-session stats.
3. Normalize each tool call by tool name + input to detect repeats.
4. Aggregate totals and rank the expensive sessions.
5. Render a report (or JSON). Input previews stay hidden unless
   `--show-commands` is set.

See [`references/report-template.md`](references/report-template.md) for the
metrics and how to act on them.

## Compatibility

| Tool | Tested with | Invoke |
|------|-------------|--------|
| Claude Code | 2.1.330 | `/session-mining` |
| opencode | 1.19.6 | `@session-mining` |

The script is tool-agnostic and only reads local files.

## Privacy and security

- Read-only. The opencode database is opened with SQLite `mode=ro`; session
  files are never modified.
- Previews are hidden by default. `--show-commands` may reveal file paths,
  command text, or secrets present in your logs.
- Do not paste raw reports containing secrets into issues or chats.
- Cost is reported only when the source records it (opencode does; Claude Code
  JSONL usually does not).

## License

MIT. See [LICENSE](LICENSE).
