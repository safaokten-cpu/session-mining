#!/usr/bin/env python3
"""session-mining - analyze Claude Code and opencode session logs.

Finds wasted steps (repeated tool calls), tool errors, and token/cost
hotspots across past sessions. Read-only: it never writes to the sources.

No third-party dependencies. Python 3.8+.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

__version__ = "1.0.0"

GREEN = "\033[32m"
RED = "\033[31m"
YELLOW = "\033[33m"
DIM = "\033[2m"
BOLD = "\033[1m"
RESET = "\033[0m"

DEFAULT_CLAUDE_DIR = Path.home() / ".claude" / "projects"
DEFAULT_OPENCODE_DB = Path.home() / ".local" / "share" / "opencode" / "opencode.db"


def color(text: str, code: str, enabled: bool) -> str:
    return f"{code}{text}{RESET}" if enabled else text


def human_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(n)


def short(text: str, limit: int = 70) -> str:
    text = re.sub(r"\s+", " ", str(text)).strip()
    return text if len(text) <= limit else text[: limit - 1] + "\u2026"


def iso_to_epoch(value: Any) -> Optional[float]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def ms_to_epoch(value: Any) -> Optional[float]:
    try:
        return float(value) / 1000.0
    except (TypeError, ValueError):
        return None


def canon(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(value)


def preview(value: Any) -> str:
    if isinstance(value, dict):
        parts = []
        for key, val in value.items():
            if key in {"content", "text", "patch", "diff"}:
                continue
            parts.append(f"{key}={short(val, 40)}")
        return ", ".join(parts) if parts else short(canon(value), 60)
    return short(value, 60)


@dataclass
class Session:
    id: str
    source: str
    title: str = ""
    user_messages: int = 0
    assistant_messages: int = 0
    tool_calls: int = 0
    tool_errors: int = 0
    tokens_input: int = 0
    tokens_output: int = 0
    tokens_cache_read: int = 0
    tokens_cache_write: int = 0
    cost: float = 0.0
    start: Optional[float] = None
    end: Optional[float] = None
    tools: Counter = field(default_factory=Counter)
    op_counter: Counter = field(default_factory=Counter)
    op_meta: Dict[str, Tuple[str, str]] = field(default_factory=dict)

    def touch_time(self, ts: Optional[float]) -> None:
        if ts is None:
            return
        if self.start is None or ts < self.start:
            self.start = ts
        if self.end is None or ts > self.end:
            self.end = ts

    def record_tool(self, name: str, raw_input: Any) -> None:
        name = name or "unknown"
        self.tool_calls += 1
        self.tools[name] += 1
        signature = name + "|" + canon(raw_input)
        key = hashlib.sha1(signature.encode("utf-8")).hexdigest()[:16]
        self.op_counter[key] += 1
        self.op_meta[key] = (name, preview(raw_input))

    def duration(self) -> Optional[float]:
        if self.start is None or self.end is None:
            return None
        return max(0.0, self.end - self.start)


def merge(into: Dict[str, Session], session: Session) -> Session:
    existing = into.get(session.id)
    if existing is None:
        into[session.id] = session
        return session
    existing.user_messages += session.user_messages
    existing.assistant_messages += session.assistant_messages
    existing.tool_calls += session.tool_calls
    existing.tool_errors += session.tool_errors
    existing.tokens_input += session.tokens_input
    existing.tokens_output += session.tokens_output
    existing.tokens_cache_read += session.tokens_cache_read
    existing.tokens_cache_write += session.tokens_cache_write
    existing.cost += session.cost
    existing.touch_time(session.start)
    existing.touch_time(session.end)
    existing.tools.update(session.tools)
    existing.op_counter.update(session.op_counter)
    existing.op_meta.update(session.op_meta)
    if not existing.title and session.title:
        existing.title = session.title
    return existing


def parse_claude_file(path: Path, sessions: Dict[str, Session]) -> None:
    fallback_id = f"claude:{path.stem}"
    try:
        fh = path.open(encoding="utf-8")
    except OSError:
        return
    with fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            kind = obj.get("type")
            if kind not in {"user", "assistant"}:
                continue
            sid = obj.get("sessionId")
            session_id = f"claude:{sid}" if sid else fallback_id
            session = sessions.get(session_id)
            if session is None:
                cwd = obj.get("cwd") or ""
                session = Session(
                    id=session_id,
                    source="claude",
                    title=Path(cwd).name if cwd else path.stem[:8],
                )
                sessions[session_id] = session
            session.touch_time(iso_to_epoch(obj.get("timestamp")))

            message = obj.get("message")
            if not isinstance(message, dict):
                continue
            usage = message.get("usage") or {}
            session.tokens_input += int(usage.get("input_tokens") or 0)
            session.tokens_output += int(usage.get("output_tokens") or 0)
            session.tokens_cache_read += int(usage.get("cache_read_input_tokens") or 0)
            session.tokens_cache_write += int(usage.get("cache_creation_input_tokens") or 0)

            content = message.get("content")
            if kind == "user":
                blocks = content if isinstance(content, list) else [{"type": "text"}]
                has_tool_result = any(isinstance(b, dict) and b.get("type") == "tool_result" for b in blocks)
                if not has_tool_result:
                    session.user_messages += 1
                for block in blocks:
                    if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("is_error"):
                        session.tool_errors += 1
            elif kind == "assistant":
                session.assistant_messages += 1
                blocks = content if isinstance(content, list) else []
                for block in blocks:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        session.record_tool(str(block.get("name") or "unknown"), block.get("input"))


def parse_claude_paths(paths: List[Path], sessions: Dict[str, Session]) -> None:
    for path in paths:
        if path.is_dir():
            for file in sorted(path.rglob("*.jsonl")):
                parse_claude_file(file, sessions)
        elif path.suffix == ".jsonl":
            parse_claude_file(path, sessions)


def opencode_connect(db_path: Path) -> sqlite3.Connection:
    uri = db_path.resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=5)


def parse_opencode_db(db_path: Path, sessions: Dict[str, Session]) -> None:
    try:
        con = opencode_connect(db_path)
    except sqlite3.Error as exc:
        print(f"warning: cannot open opencode db {db_path}: {exc}", file=sys.stderr)
        return
    con.row_factory = sqlite3.Row
    try:
        cols = {row[1] for row in con.execute("PRAGMA table_info(session)")}
        if not cols:
            return
        wanted = [
            "id", "title", "agent", "model", "cost", "tokens_input", "tokens_output",
            "tokens_cache_read", "tokens_cache_write", "time_created", "time_updated",
        ]
        select = ", ".join(c for c in wanted if c in cols)
        for row in con.execute(f"SELECT {select} FROM session"):
            sid = row["id"]
            session = Session(
                id=f"opencode:{sid}",
                source="opencode",
                title=(row["title"] if "title" in cols and row["title"] else sid[:8]),
            )
            if "cost" in cols:
                session.cost = float(row["cost"] or 0.0)
            for col, attr in [
                ("tokens_input", "tokens_input"),
                ("tokens_output", "tokens_output"),
                ("tokens_cache_read", "tokens_cache_read"),
                ("tokens_cache_write", "tokens_cache_write"),
            ]:
                if col in cols:
                    setattr(session, attr, int(row[col] or 0))
            if "time_created" in cols:
                session.touch_time(ms_to_epoch(row["time_created"]))
            if "time_updated" in cols:
                session.touch_time(ms_to_epoch(row["time_updated"]))
            sessions[session.id] = session

        for row in con.execute("SELECT session_id, data FROM message"):
            session = sessions.get(f"opencode:{row['session_id']}")
            if session is None:
                continue
            try:
                data = json.loads(row["data"])
            except (json.JSONDecodeError, TypeError):
                continue
            role = data.get("role")
            if role == "user":
                session.user_messages += 1
            elif role == "assistant":
                session.assistant_messages += 1

        for row in con.execute("SELECT session_id, data FROM part"):
            session = sessions.get(f"opencode:{row['session_id']}")
            if session is None:
                continue
            try:
                data = json.loads(row["data"])
            except (json.JSONDecodeError, TypeError):
                continue
            if data.get("type") != "tool":
                continue
            state = data.get("state") or {}
            metadata = state.get("metadata") or {}
            session.record_tool(str(data.get("tool") or "unknown"), state.get("input"))
            exit_code = metadata.get("exit")
            failed = state.get("status") == "error" or (isinstance(exit_code, int) and exit_code != 0)
            if failed:
                session.tool_errors += 1
    except sqlite3.Error as exc:
        print(f"warning: error reading opencode db {db_path}: {exc}", file=sys.stderr)
    finally:
        con.close()


def detect_kind(path: Path) -> Optional[str]:
    if path.is_dir():
        return "claude-dir"
    if path.suffix == ".jsonl":
        return "claude-file"
    try:
        with path.open("rb") as fh:
            if fh.read(16).startswith(b"SQLite format 3"):
                return "opencode-db"
    except OSError:
        return None
    if path.suffix in {".db", ".sqlite", ".sqlite3"}:
        return "opencode-db"
    return None


def load_sessions(sources: List[Path]) -> Dict[str, Session]:
    sessions: Dict[str, Session] = {}
    claude_paths: List[Path] = []
    for source in sources:
        kind = detect_kind(source)
        if kind in {"claude-dir", "claude-file"}:
            claude_paths.append(source)
        elif kind == "opencode-db":
            parse_opencode_db(source, sessions)
        else:
            print(f"warning: unrecognized source, skipping: {source}", file=sys.stderr)
    if claude_paths:
        parse_claude_paths(claude_paths, sessions)
    return sessions


def aggregate(sessions: Dict[str, Session]) -> Dict[str, Any]:
    total = {
        "sessions": len(sessions),
        "user_messages": sum(s.user_messages for s in sessions.values()),
        "assistant_messages": sum(s.assistant_messages for s in sessions.values()),
        "tool_calls": sum(s.tool_calls for s in sessions.values()),
        "tool_errors": sum(s.tool_errors for s in sessions.values()),
        "tokens_input": sum(s.tokens_input for s in sessions.values()),
        "tokens_output": sum(s.tokens_output for s in sessions.values()),
        "tokens_cache_read": sum(s.tokens_cache_read for s in sessions.values()),
        "tokens_cache_write": sum(s.tokens_cache_write for s in sessions.values()),
        "cost": sum(s.cost for s in sessions.values()),
    }
    tools: Counter = Counter()
    for s in sessions.values():
        tools.update(s.tools)
    total["tools"] = tools
    return total


def repeated_ops(sessions: Dict[str, Session], show_commands: bool, top: int) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for s in sessions.values():
        for key, count in s.op_counter.items():
            if count < 2:
                continue
            tool, preview_text = s.op_meta.get(key, ("unknown", ""))
            label = f"{tool} {preview_text}" if show_commands else f"{tool} (#{key[:6]})"
            rows.append({
                "session": s.title or s.id,
                "source": s.source,
                "operation": label,
                "count": count,
                "wasted": count - 1,
            })
    rows.sort(key=lambda r: (r["count"], r["wasted"]), reverse=True)
    return rows[:top]


def render_report(sessions: Dict[str, Session], total: Dict[str, Any], repeated: List[Dict[str, Any]], show_commands: bool, top: int, use_color: bool) -> str:
    out: List[str] = []
    out.append(color(f"session-mining {__version__}", BOLD, use_color))
    out.append(f"Sessions: {total['sessions']}   User: {total['user_messages']}   Assistant: {total['assistant_messages']}   Tool calls: {total['tool_calls']}   Tool errors: {total['tool_errors']}")
    out.append(
        "Tokens: "
        f"in {human_tokens(total['tokens_input'])}  "
        f"out {human_tokens(total['tokens_output'])}  "
        f"cache-read {human_tokens(total['tokens_cache_read'])}  "
        f"cache-write {human_tokens(total['tokens_cache_write'])}"
    )
    if total["cost"]:
        out.append(f"Cost: ${total['cost']:.2f}")

    out.append("")
    out.append(color("Top tools", BOLD, use_color))
    if total["tools"]:
        for name, count in total["tools"].most_common(top):
            out.append(f"  {name:<16} {count}")
    else:
        out.append("  (none)")

    out.append("")
    out.append(color("Repeated operations (wasted steps)", BOLD, use_color))
    if repeated:
        wasted = sum(r["wasted"] for r in repeated)
        out.append(f"  {wasted} repeated call(s) that could be cached or avoided")
        for r in repeated:
            out.append(f"  x{r['count']:<3} {r['operation']}  {DIM}<- {short(r['session'], 40)}{RESET}" if use_color else f"  x{r['count']:<3} {r['operation']}  <- {short(r['session'], 40)}")
    else:
        out.append("  (none)")

    out.append("")
    out.append(color("Error hotspots", BOLD, use_color))
    errored = [(s.title or s.id, s.tool_errors, s.source) for s in sessions.values() if s.tool_errors]
    if errored:
        errored.sort(key=lambda x: x[1], reverse=True)
        for title, errors, source in errored[:top]:
            out.append(f"  {errors:<4} {short(title, 50)} [{source}]")
    else:
        out.append("  (none)")

    out.append("")
    out.append(color("Most expensive sessions", BOLD, use_color))
    ranked = sorted(sessions.values(), key=lambda s: (s.cost, s.tokens_input + s.tokens_output), reverse=True)
    for s in ranked[:top]:
        if not (s.cost or s.tokens_input or s.tokens_output):
            continue
        dur = s.duration()
        dur_text = f"  {dur/60:.0f}m" if dur and dur >= 60 else (f"  {dur:.0f}s" if dur else "")
        out.append(
            f"  {short(s.title or s.id, 40):<42} [{s.source}]  "
            f"${s.cost:.2f}  in {human_tokens(s.tokens_input)}  out {human_tokens(s.tokens_output)}{dur_text}"
        )

    if not show_commands:
        out.append("")
        out.append(color("note: input previews hidden. Re-run with --show-commands to reveal them.", DIM, use_color))
    return "\n".join(out)


def render_json(sessions: Dict[str, Session], total: Dict[str, Any], repeated: List[Dict[str, Any]]) -> str:
    payload = {
        "tool": "session-mining",
        "version": __version__,
        "totals": {k: v for k, v in total.items() if k != "tools"},
        "tools": dict(total["tools"].most_common()),
        "repeated_operations": repeated,
        "sessions": [
            {
                "id": s.id,
                "source": s.source,
                "title": s.title,
                "user_messages": s.user_messages,
                "assistant_messages": s.assistant_messages,
                "tool_calls": s.tool_calls,
                "tool_errors": s.tool_errors,
                "tokens_input": s.tokens_input,
                "tokens_output": s.tokens_output,
                "tokens_cache_read": s.tokens_cache_read,
                "tokens_cache_write": s.tokens_cache_write,
                "cost": s.cost,
                "duration_seconds": round(s.duration(), 2) if s.duration() is not None else None,
                "tools": dict(s.tools),
            }
            for s in sessions.values()
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def default_sources() -> List[Path]:
    sources: List[Path] = []
    if DEFAULT_CLAUDE_DIR.exists():
        sources.append(DEFAULT_CLAUDE_DIR)
    if DEFAULT_OPENCODE_DB.exists():
        sources.append(DEFAULT_OPENCODE_DB)
    return sources


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="parse_sessions.py",
        description="Analyze Claude Code and opencode session logs for wasted steps, errors, and cost hotspots.",
    )
    parser.add_argument("--source", action="append", default=[], help="file, directory, or opencode .db (repeatable). Defaults to ~/.claude/projects and the opencode db if present.")
    parser.add_argument("--claude-dir", help="Claude projects directory (default: ~/.claude/projects)")
    parser.add_argument("--opencode-db", help="opencode SQLite database (default: ~/.local/share/opencode/opencode.db)")
    parser.add_argument("--session", help="only sessions whose id/title contains this substring")
    parser.add_argument("--top", type=int, default=10, help="rows per section (default: 10)")
    parser.add_argument("--show-commands", action="store_true", help="include tool input previews in repeated operations")
    parser.add_argument("--json", action="store_true", help="print a machine-readable JSON report")
    parser.add_argument("--no-color", action="store_true", help="disable colored output")
    parser.add_argument("--list", action="store_true", help="list discovered sessions and exit")
    parser.add_argument("--version", action="version", version=f"session-mining {__version__}")
    args = parser.parse_args(argv)

    sources: List[Path] = [Path(p) for p in args.source]
    if args.claude_dir:
        sources.append(Path(args.claude_dir))
    if args.opencode_db:
        sources.append(Path(args.opencode_db))
    if not sources:
        sources = default_sources()
    if not sources:
        raise SystemExit("error: no sources found. Use --source, --claude-dir, or --opencode-db.")

    sessions = load_sessions(sources)
    if args.session:
        needle = args.session.lower()
        sessions = {k: s for k, s in sessions.items() if needle in (s.id + " " + s.title).lower()}

    if not sessions:
        print("no sessions found", file=sys.stderr)
        return 1

    if args.list:
        for s in sorted(sessions.values(), key=lambda x: (x.source, x.title or x.id)):
            print(f"{s.source:<9} {s.id:<40} {short(s.title or '', 50)}")
        return 0

    total = aggregate(sessions)
    repeated = repeated_ops(sessions, args.show_commands, max(args.top, 1))

    if args.json:
        print(render_json(sessions, total, repeated))
    else:
        use_color = sys.stdout.isatty() and not args.no_color
        print(render_report(sessions, total, repeated, args.show_commands, max(args.top, 1), use_color))
    return 0


if __name__ == "__main__":
    sys.exit(main())
