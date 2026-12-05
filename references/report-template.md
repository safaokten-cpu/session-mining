# Report guide

The report is meant to answer three questions: where did the time go, where
did the tokens go, and what repeats.

## Sections

### Header

Totals across the selected sessions: session count, user/assistant messages,
tool calls, tool errors, tokens (input, output, cache-read, cache-write), and
cost when the source records it.

### Top tools

The most-called tools by name. A very high count for one tool usually means
the workflow can be batched, scripted, or cached.

### Repeated operations (wasted steps)

Identical tool calls (same tool and same input) that happened more than once
in a session. Each repeat is a candidate for caching or removal. Inputs are
hidden by default; use `--show-commands` to reveal them.

### Error hotspots

Sessions with failed tool calls. For opencode, a non-zero `metadata.exit` or a
`status: "error"` counts as an error. For Claude Code, a `tool_result` with
`is_error: true` counts.

### Most expensive sessions

Sessions ranked by cost (when available), then by input + output tokens. Long
durations are shown next to the numbers.

## Metrics reference

| Metric | Meaning |
|--------|---------|
| `tokens_input` | Prompt tokens sent to the model |
| `tokens_output` | Tokens generated |
| `tokens_cache_read` | Prompt tokens served from the prompt cache |
| `tokens_cache_write` | Tokens written to the prompt cache |
| `tool_calls` | Total tool invocations |
| `tool_errors` | Tool invocations that failed |
| `wasted` | Repeated calls in a session minus the first |
| `duration_seconds` | Last timestamp minus first timestamp |

## Interpreting the numbers

- **High cache-read, low cache-write** is usually healthy: the prompt cache is
  being reused.
- **High input with low output** suggests large context that may not be
  needed.
- **Many repeats of the same read/test** suggests missing state or a loop.
- **Many errors in one tool** suggests a bad interface or missing setup.

## Acting on it

- Replace a repeated command with a small script.
- Cache expensive lookups in a file.
- Add a hook or checklist to stop repeated failed attempts.
- Split long sessions so context does not grow without bound.
