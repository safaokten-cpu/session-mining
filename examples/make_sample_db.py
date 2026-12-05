#!/usr/bin/env python3
"""Build a tiny synthetic opencode session DB for the examples.

Usage: python3 examples/make_sample_db.py
Writes: examples/opencode-sample.db
"""
import json
import sqlite3
from pathlib import Path

OUT = Path(__file__).resolve().parent / "opencode-sample.db"


def main() -> None:
    if OUT.exists():
        OUT.unlink()
    con = sqlite3.connect(OUT)
    cur = con.cursor()
    cur.execute(
        "CREATE TABLE session (id TEXT, title TEXT, cost REAL, tokens_input INTEGER, "
        "tokens_output INTEGER, tokens_cache_read INTEGER, tokens_cache_write INTEGER, "
        "time_created INTEGER, time_updated INTEGER)"
    )
    cur.execute("CREATE TABLE message (id TEXT, session_id TEXT, data TEXT)")
    cur.execute("CREATE TABLE part (id TEXT, session_id TEXT, message_id TEXT, data TEXT)")

    sid = "ses_demo"
    cur.execute(
        "INSERT INTO session VALUES (?,?,?,?,?,?,?,?,?)",
        (sid, "Fix login redirect bug", 0.0123, 4200, 350, 1800, 0, 1767348000000, 1767348060000),
    )

    messages = [
        ("msg_1", {"role": "user"}),
        ("msg_2", {"role": "assistant", "tokens": {"input": 1200, "output": 120}, "cost": 0.004}),
        ("msg_3", {"role": "assistant", "tokens": {"input": 1500, "output": 110}, "cost": 0.004}),
        ("msg_4", {"role": "assistant", "tokens": {"input": 1500, "output": 120}, "cost": 0.0043}),
    ]
    for mid, data in messages:
        cur.execute("INSERT INTO message VALUES (?,?,?)", (mid, sid, json.dumps(data)))

    parts = [
        ("p1", "msg_1", {"type": "text", "text": "The login redirect is broken."}),
        ("p2", "msg_2", {"type": "tool", "tool": "read", "callID": "c1", "state": {"status": "completed", "input": {"path": "src/auth/login.ts"}, "metadata": {"exit": 0}}}),
        ("p3", "msg_3", {"type": "tool", "tool": "read", "callID": "c2", "state": {"status": "completed", "input": {"path": "src/auth/login.ts"}, "metadata": {"exit": 0}}}),
        ("p4", "msg_3", {"type": "tool", "tool": "bash", "callID": "c3", "state": {"status": "completed", "input": {"command": "npm test"}, "metadata": {"exit": 1}}}),
        ("p5", "msg_4", {"type": "tool", "tool": "bash", "callID": "c4", "state": {"status": "completed", "input": {"command": "npm test"}, "metadata": {"exit": 1}}}),
        ("p6", "msg_4", {"type": "tool", "tool": "edit", "callID": "c5", "state": {"status": "completed", "input": {"path": "src/auth/login.ts"}, "metadata": {"exit": 0}}}),
    ]
    for pid, mid, data in parts:
        cur.execute("INSERT INTO part VALUES (?,?,?,?)", (pid, sid, mid, json.dumps(data)))

    con.commit()
    con.close()
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
