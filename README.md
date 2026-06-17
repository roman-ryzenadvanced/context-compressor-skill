<div align="center">

# 🗜️ Context Compressor Skill

### Token-saving context compression for AI agents

**60–95% fewer tokens · zero dependencies · pure Python · any agent**

</div>

<p align="center">
  <a href="#get-started">Install</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#credits">Credits</a> ·
  <a href="SKILL.md">Skill Docs</a>
</p>

---

Context Compressor is a standalone skill that compresses everything your AI agent reads — tool outputs, search results, JSON data, build logs, source code, and git diffs — **before** it reaches the LLM. Same information, fraction of the tokens.

Works with **any** agent or coding tool: Hermes, Claude Code, OpenAI Codex, Cursor, Claw, Aider, or your own custom agent. If it can run Python scripts or call Python functions, it can use this.

## Why?

On Opus-class models, output tokens cost **5× input**. And a huge chunk of what agents send to the model is waste — verbose JSON, repetitive search results, noisy build logs. This skill cuts that waste by 60-95%.

| Workload | Before | After | Savings |
|---|---:|---:|---:|
| JSON array (20 items) | 801 chars | 245 chars | **69%** |
| Search results (14 matches) | 680 chars | 340 chars | **50%** |
| Build log (30 lines) | 1,200 chars | 400 chars | **67%** |
| Source code (100+ lines) | 4,000 chars | 1,200 chars | **70%** |

## Get Started

### As a Python library

```python
import sys
sys.path.insert(0, "scripts")
from compress import compress

result = compress(large_tool_output)
print(result.compressed)         # Compressed text
print(f"{result.ratio:.0%}")     # e.g. 31%
print(result.tokens_saved_estimate)
```

### As a CLI (from any agent or shell)

```bash
# Auto-detect content type and compress
cat large_output.txt | python scripts/compress.py

# JSON output with stats
cat data.json | python scripts/compress.py --json

# Retrieve original from a CCR marker
python scripts/retrieve.py abc123def456
```

### In an agent session (Hermes, Claude Code, etc.)

Load the `context-compressor` skill. The agent will automatically:
1. Compress large tool outputs before sending to the LLM
2. Retrieve originals via CCR markers when needed
3. Apply output token reduction patterns (no ceremony, no restated code)

## How It Works

```
Tool output (search, JSON, logs, code, diff...)
    │
    ▼
ContentRouter ── auto-detects type ──┐
    │                                 │
    ├─ JSON array ────→ SmartCrusher (schema header + CSV rows)
    ├─ Search results → SearchCompressor (group by file, limit, boost errors)
    ├─ Build logs ────→ LogCompressor (keep errors, dedup warnings, keep tail)
    ├─ Source code ───→ CodeCompressor (strip comments, keep signatures)
    ├─ Git diff ──────→ DiffCompressor (limit hunks, trim context)
    └─ Plain text ───→ TextCompressor (collapse whitespace, trim filler)
    │
    ▼
Compressed output + optional <<ccr:HASH>> marker
    │
    ▼
LLM receives fewer tokens, same information
```

### CCR (Compress-Cache-Retrieve)

When compression drops content (lossy), a marker is emitted:

```
<<ccr:abc123def456,15_rows_offloaded>>
```

The original is cached locally. The agent retrieves it on demand:

```python
from ccr_store import retrieve_original
original = retrieve_original("abc123def456")
```

### Output Token Reduction

Beyond compressing *input*, the skill teaches agents to reduce *output*:

- **No ceremony preambles** — drop "Let me...", "I'll now..."
- **Don't restate code** the user shared — reference line numbers
- **Match effort to turn type:**
  - New question → full detailed response
  - Resuming after successful tool call → terse (report + proceed)
  - Error → full effort (diagnose + debug)
- **Don't reprint files** you just read — show only the diff

## Compressors

### SmartCrusher (JSON arrays)

Converts verbose JSON arrays into a compact schema header + CSV rows:

```
Before: [{"id":0,"status":"ok","msg":"line 0"}, ... 100 items]

After:  [100]{id:int,status:string,msg:string}
        0,ok,line 0
        1,ok,line 1
        ...
        <<ccr:abc123,70_items_offloaded>>
```

Keeps: first/last fractions, error items, change points. Drops: redundant middle items (cached via CCR).

### SearchCompressor (grep/ripgrep)

- Groups matches by file (path emitted once, then `line:content`)
- Max 5 matches per file (keeps first + last + highest-scored)
- Max 15 files, 30 total matches
- Boosts lines containing error keywords
- CCR marker for dropped matches

### LogCompressor (build/test output)

- Keeps all ERROR/FAIL/FATAL lines with surrounding context
- Deduplicates consecutive repeated lines → `[repeated N times]`
- Keeps summary lines (PASSED, FAILED, test counts)
- Limits stack traces to first N lines
- Keeps the tail (last 20 lines — where errors surface)

### CodeCompressor (source code)

- Strips comments and trailing whitespace
- Removes blank lines
- For long files (>100 lines): keeps signatures + imports only
- Python: uses AST for precise signature extraction
- Other languages: regex heuristics for structural lines
- Multi-language: Python, JS, TS, Go, Rust, Java, C/C++, Ruby, PHP, Swift, Kotlin, Shell

### DiffCompressor (git diffs)

- Limits context lines per hunk (default 2, not 3)
- Limits hunks per file (default 10)
- Limits total files (default 20)
- Always keeps additions and deletions

## File Structure

```
context-compressor-skill/
├── SKILL.md                 ← Agent-readable skill instructions
├── README.md                ← This file
├── LICENSE                  ← Apache 2.0
├── scripts/
│   ├── compress.py          ← Main entry + ContentRouter (auto-detect)
│   ├── smart_crusher.py     ← JSON array compressor
│   ├── search_compressor.py ← grep/ripgrep compressor
│   ├── code_compressor.py   ← Source code compressor
│   ├── log_compressor.py    ← Build/test log compressor
│   ├── diff_compressor.py   ← Git diff compressor
│   ├── text_compressor.py   ← Plain text compressor
│   ├── ccr_store.py         ← CCR store (Compress-Cache-Retrieve)
│   └── retrieve.py          ← Retrieve original by hash
├── examples/
│   └── demo.py              ← Usage examples
└── tests/
    └── test_compress.py     ← Test suite
```

## Configuration

### CCR Store Location

```bash
# Default: ~/.cache/ccr-store/
export CCR_STORE_DIR=/path/to/custom/store
```

### Tuning Compression

```python
# SmartCrusher — control how many items to keep
compress(json_data, max_items=10, first_fraction=0.3, last_fraction=0.15)

# SearchCompressor — control match limits
compress(search_output, max_per_file=3, max_files=10, max_total=20)

# LogCompressor — control error/warning limits
compress(logs, max_errors=5, max_warnings=3, max_total=50)

# CodeCompressor — control signature mode
compress(code, max_lines=50, keep_signatures_only=True)

# DiffCompressor — control hunk limits
compress(diff, max_context=1, max_hunks_per_file=5, max_files=10)
```

## Agent Integration

### Hermes Agent

```bash
# Install as a skill
hermes skills install https://github.com/roman-ryzenadvanced/context-compressor-skill
```

Or manually copy `SKILL.md` + `scripts/` to `~/.hermes/skills/context-compressor/`.

### Claude Code

Copy `SKILL.md` to your project's `.claude/skills/` directory, or reference the scripts directly.

### Any Agent / Custom

```python
import sys
sys.path.insert(0, "/path/to/context-compressor-skill/scripts")
from compress import compress, compress_messages

# Compress tool outputs before sending to your LLM
result = compress(tool_output)
messages_to_send = [{"role": "assistant", "content": result.compressed}]
```

## Credits

This skill implements token-saving algorithms inspired by **[Headroom](https://github.com/chopratejas/headroom)** by **[Tejas Chopra](https://github.com/chopratejas)**.

### Original Project

- **Repository:** [github.com/chopratejas/headroom](https://github.com/chopratejas/headroom)
- **Author:** [Tejas Chopra (@chopratejas)](https://github.com/chopratejas)
- **License:** Apache 2.0
- **Description:** "The context compression layer for AI agents — 60-95% fewer tokens, library, proxy, MCP, 6 algorithms, local-first, reversible"

### What Was Adapted

This skill is a **zero-dependency, pure-Python reimplementation** of Headroom's core compression algorithms, designed for maximum portability across agent frameworks:

| Algorithm | Source in Headroom | In This Skill |
|---|---|---|
| SmartCrusher (JSON) | `headroom/transforms/smart_crusher.py` (Rust-backed) | `scripts/smart_crusher.py` (pure Python) |
| SearchCompressor | `headroom/transforms/search_compressor.py` (Rust-backed) | `scripts/search_compressor.py` (pure Python) |
| LogCompressor | `headroom/transforms/log_compressor.py` (Rust-backed) | `scripts/log_compressor.py` (pure Python) |
| CodeCompressor | `headroom/transforms/code_compressor.py` (tree-sitter) | `scripts/code_compressor.py` (AST + regex) |
| DiffCompressor | `headroom/transforms/diff_compressor.py` (Rust-backed) | `scripts/diff_compressor.py` (pure Python) |
| ContentRouter | `headroom/transforms/content_router.py` | `scripts/compress.py` (auto-detect) |
| CCR | `headroom/ccr/` | `scripts/ccr_store.py` (local file store) |
| Output Token Reduction | `headroom/proxy/output_shaper.py` + `output_savings.py` | SKILL.md patterns |

### What's NOT Included (see original Headroom)

- **Rust core** (`headroom._core`) — this skill uses pure Python for portability
- **Kompress ML model** — ML-based text compression (requires PyTorch)
- **Proxy mode** — drop-in HTTP proxy for any LLM provider
- **Cross-agent memory** — shared store across Claude, Codex, Gemini
- **`headroom learn`** — mines failed sessions for corrections
- **CacheAligner** — KV cache prefix stabilization
- **MCP server mode** — tools for MCP clients

If you need these features, use the [original Headroom](https://github.com/chopratejas/headroom) directly (`pip install headroom-ai`).

### Additional References

- **LongCodeZip** — "Compress Long Context for Code Language Models" ([arxiv.org/abs/2510.00446](https://arxiv.org/abs/2510.00446)) — academic reference for AST-based code compression used in Headroom's CodeCompressor

## License

Apache License 2.0 — same as the original Headroom project.

See [LICENSE](LICENSE) for the full text.
