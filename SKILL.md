---
name: context-compressor
description: "Token-saving context compression for AI agents. 60-95% fewer tokens on tool outputs, search results, JSON, logs, code, and diffs. Zero-dependency Python. Works with any agent: Hermes, Claude Code, Codex, Cursor, Claw, or custom."
version: 1.0.0
author: Roman (uroma2)
license: Apache-2.0
tags: [tokens, compression, context, optimization, cost-reduction]
homepage: https://github.com/roman-ryzenadvanced/context-compressor-skill
---

# Context Compressor — Token Saving for AI Agents

Reduce token usage by 60-95% on tool outputs, search results, JSON arrays, build logs, source code, and git diffs — before they reach the LLM. Zero external dependencies, pure Python 3.

## What It Does

Compresses everything your AI agent reads before sending it to the model:

| Content Type | Compressor | Savings |
|---|---|---|
| JSON arrays | SmartCrusher | 60-80% |
| Search results (grep/rg) | SearchCompressor | 70-92% |
| Build/test logs | LogCompressor | 80-95% |
| Source code | CodeCompressor | 30-70% |
| Git diffs | DiffCompressor | 40-60% |
| Plain text | TextCompressor | 20-40% |

## Quick Start

### As a Library (Python)

```python
import sys
sys.path.insert(0, "scripts")
from compress import compress, compress_messages

# Compress a single output
result = compress(large_tool_output)
print(result.compressed)        # Compressed text
print(result.ratio)             # e.g. 0.31 (69% saved)
print(result.tokens_saved_estimate)

# Compress all tool outputs in a message list
messages = [
    {"role": "user", "content": "Find all TODO comments"},
    {"role": "tool", "content": huge_grep_output},
]
compressed_msgs, stats = compress_messages(messages)
# Send compressed_msgs to your LLM instead
```

### As a CLI (any agent / shell)

```bash
# Auto-detect and compress from stdin
cat large_output.txt | python scripts/compress.py

# With JSON stats output
cat data.json | python scripts/compress.py --json

# Force a specific compressor
cat search_results.txt | python scripts/compress.py --type search_results

# Retrieve original content from a CCR marker
python scripts/retrieve.py abc123def456
```

### In an Agent Skill (Hermes, Claude Code, etc.)

Load this skill when processing large tool outputs. The agent should:

1. **Before sending tool output to the LLM:** Run it through `compress()`
2. **When you see a `<<ccr:HASH>>` marker** and need the full original: Call `retrieve.py` with the hash
3. **Match the compressor to content type** or let `ContentRouter` auto-detect

## How It Works

```
Tool output (search results, JSON, logs, code...)
    │
    ▼
ContentRouter ─── detects type ───┐
    │                              │
    ├── JSON array ──→ SmartCrusher (schema + CSV)
    ├── Search results → SearchCompressor (group, limit, boost errors)
    ├── Build logs ───→ LogCompressor (keep errors, dedup, tail)
    ├── Source code ──→ CodeCompressor (AST/regex, keep signatures)
    ├── Git diff ─────→ DiffCompressor (limit hunks, context)
    └── Plain text ──→ TextCompressor (collapse, trim filler)
    │
    ▼
Compressed output + optional CCR marker
    │
    ▼
LLM (fewer tokens, same information)
```

### CCR (Compress-Cache-Retrieve)

When compression drops content (lossy), a marker is emitted:

```
<<ccr:abc123def456,15_rows_offloaded>>
```

The original is cached locally (`~/.cache/ccr-store/`). The agent can retrieve it with:

```bash
python scripts/retrieve.py abc123def456
```

Or in Python:
```python
from ccr_store import retrieve_original
original = retrieve_original("abc123def456")
```

## When to Compress

| Situation | Compress? |
|---|---|
| Tool output > 500 chars | ✅ Yes |
| JSON array with 15+ items | ✅ Yes (SmartCrusher) |
| Search results with 10+ matches | ✅ Yes (SearchCompressor) |
| Build/test logs > 50 lines | ✅ Yes (LogCompressor) |
| Source code > 100 lines | ✅ Yes (CodeCompressor) |
| Git diff > 50 lines | ✅ Yes (DiffCompressor) |
| Small outputs (< 500 chars) | ❌ No (overhead not worth it) |
| Exact file contents for editing | ❌ No (need verbatim) |
| Error messages for debugging | ❌ No (keep full) |

## Output Token Reduction

Beyond compressing *input*, agents should also reduce *output* tokens:

- **No ceremony preambles** — drop "Let me...", "I'll now...", "Great!"
- **Don't restate code** the user just shared — reference line numbers
- **Match effort to turn type:**
  - New user question → full detailed response
  - Resuming after a successful tool call → terse (just report + proceed)
  - Error encountered → full effort (diagnose + debug)
- **Don't reprint files** you just read — show only the diff

## Configuration

### CCR Store Location

```bash
# Default: ~/.cache/ccr-store/
export CCR_STORE_DIR=/path/to/custom/store
```

### Compression Thresholds

Each compressor accepts kwargs to tune aggressiveness:

```python
# SmartCrusher
compress(json_data, max_items=10, first_fraction=0.3, last_fraction=0.15)

# SearchCompressor
compress(search_output, max_per_file=3, max_files=10, max_total=20)

# LogCompressor
compress(logs, max_errors=5, max_warnings=3, max_total=50)

# CodeCompressor
compress(code, max_lines=50, keep_signatures_only=True)

# DiffCompressor
compress(diff, max_context=1, max_hunks_per_file=5, max_files=10)
```

## File Structure

```
context-compressor-skill/
├── SKILL.md              ← This file (agent-readable instructions)
├── README.md             ← Human-readable docs
├── LICENSE               ← Apache 2.0
├── scripts/
│   ├── compress.py       ← Main entry point + ContentRouter
│   ├── smart_crusher.py  ← JSON array compressor
│   ├── search_compressor.py ← grep/ripgrep compressor
│   ├── code_compressor.py   ← Source code compressor
│   ├── log_compressor.py    ← Build/test log compressor
│   ├── diff_compressor.py   ← Git diff compressor
│   ├── text_compressor.py   ← Plain text compressor
│   ├── ccr_store.py      ← CCR (Compress-Cache-Retrieve) store
│   └── retrieve.py       ← Retrieve original by hash
├── examples/
│   └── demo.py           ← Usage examples
└── tests/
    └── test_compress.py  ← Test suite
```

## Credits

This skill implements token-saving algorithms inspired by [**Headroom**](https://github.com/chopratejas/headroom) by [Tejas Chopra](https://github.com/chopratejas).

- **Original project:** [github.com/chopratejas/headroom](https://github.com/chopratejas/headroom)
- **Original license:** Apache 2.0
- **Algorithms adapted:** SmartCrusher (JSON), SearchCompressor, LogCompressor, CodeCompressor, DiffCompressor, ContentRouter, CCR (Compress-Cache-Retrieve), output token reduction patterns

This implementation is a zero-dependency, pure-Python reimplementation of the compression algorithms for maximum portability across agent frameworks. The original Headroom project includes Rust-backed implementations, ML-based text compression (Kompress), proxy mode, and cross-agent memory — see the [original repo](https://github.com/chopratejas/headroom) for those features.

## License

Apache 2.0 — same as the original Headroom project.
