#!/usr/bin/env python3
"""
LogCompressor — Build/test/log output compressor.

Compresses log output by:
1. Keeping all ERROR/FAIL/FATAL lines (with context)
2. Deduplicating repeated warnings → "[repeated N times]"
3. Keeping summary lines (PASSED, FAILED, test counts)
4. Limiting stack traces to first N lines
5. Dropping verbose INFO/DEBUG lines
6. Keeping the tail (last N lines) since errors surface there

Achieves 80-95% token savings on build/test logs.

Inspired by Headroom's LogCompressor.
https://github.com/chopratejas/headroom
"""

import re
import sys
from dataclasses import dataclass, field
from enum import Enum

from ccr_store import make_marker, store_original

class LogLevel(Enum):
    ERROR = "error"
    FAIL = "fail"
    WARN = "warn"
    INFO = "info"
    DEBUG = "debug"
    TRACE = "trace"
    UNKNOWN = "unknown"


# Level detection patterns
_LEVEL_PATTERNS = [
    (re.compile(r"\b(ERROR|ERR)\b", re.I), LogLevel.ERROR),
    (re.compile(r"\b(FAIL|FAILED|FATAL|CRITICAL)\b", re.I), LogLevel.ERROR),
    (re.compile(r"\b(WARN|WARNING)\b", re.I), LogLevel.WARN),
    (re.compile(r"\b(INFO)\b", re.I), LogLevel.INFO),
    (re.compile(r"\b(DEBUG|DBG)\b", re.I), LogLevel.DEBUG),
    (re.compile(r"\b(TRACE)\b", re.I), LogLevel.TRACE),
]

# Stack trace patterns
_PY_TRACEBACK = re.compile(r"Traceback \(most recent call last\)")
_PY_EXCEPTION = re.compile(r"^\w*(Error|Exception):")
_JS_STACK = re.compile(r"^\s+at\s+[\w$.]+\(")
_JAVA_STACK = re.compile(r"^\s+at\s+[\w.]+\(")

# Summary patterns
_SUMMARY_PATTERNS = [
    re.compile(r"^\s*(PASSED|FAILED|SKIPPED|ERROR)", re.I),
    re.compile(r"^\s*\d+ (passed|failed|skipped|error)", re.I),
    re.compile(r"^\s*(Tests|Test Suites):", re.I),
    re.compile(r"^\s*=+\s*\d+ (passed|failed)", re.I),
    re.compile(r"^\s*(BUILD|TEST)\s+(SUCCESS|FAILURE|PASSED|FAILED)", re.I),
    re.compile(r"^\s*npm (ERR|error)|yarn error|cargo error", re.I),
    re.compile(r"^\s*✓|^\s*✗|^\s*✔|^\s*✘"),
]

# Separator patterns
_SEP_PATTERN = re.compile(r"^[=\-_]{3,}$")


@dataclass
class LogLine:
    """A single log line with metadata."""
    line_number: int
    content: str
    level: LogLevel = LogLevel.UNKNOWN
    is_stack_trace: bool = False
    is_summary: bool = False
    is_separator: bool = False
    score: float = 0.0


def _detect_level(line: str) -> LogLevel:
    """Detect log level of a line."""
    for pattern, level in _LEVEL_PATTERNS:
        if pattern.search(line):
            return level
    return LogLevel.UNKNOWN


def _is_stack_trace(line: str) -> bool:
    """Check if a line is part of a stack trace."""
    return bool(
        _PY_TRACEBACK.search(line)
        or _PY_EXCEPTION.match(line)
        or _JS_STACK.match(line)
        or _JAVA_STACK.match(line)
    )


def _is_summary(line: str) -> bool:
    """Check if a line is a summary/result line."""
    return any(p.search(line) for p in _SUMMARY_PATTERNS)


def _is_separator(line: str) -> bool:
    """Check if a line is a separator."""
    return bool(_SEP_PATTERN.match(line.strip()))


def _normalize_for_dedup(line: str) -> str:
    """Normalize a line for deduplication (replace variable parts)."""
    # Replace numbers, hashes, timestamps, paths
    norm = re.sub(r"\d+", "N", line)
    norm = re.sub(r"[a-f0-9]{8,}", "HASH", norm)
    norm = re.sub(r"\d{4}-\d{2}-\d{2}", "DATE", norm)
    norm = re.sub(r"\d{2}:\d{2}:\d{2}", "TIME", norm)
    return norm.strip()


def parse_lines(content: str) -> list[LogLine]:
    """Parse log content into structured lines."""
    lines = content.splitlines()
    result = []
    in_traceback = False

    for i, line in enumerate(lines):
        ll = LogLine(line_number=i, content=line)

        # Track traceback state
        if _PY_TRACEBACK.search(line):
            in_traceback = True
        elif line.strip() and not line.startswith(" ") and not line.startswith("\t") and in_traceback:
            in_traceback = False

        ll.level = _detect_level(line)
        ll.is_stack_trace = in_traceback or _is_stack_trace(line)
        ll.is_summary = _is_summary(line)
        ll.is_separator = _is_separator(line)

        # Score
        if ll.level == LogLevel.ERROR:
            ll.score = 10.0
        elif ll.is_summary:
            ll.score = 8.0
        elif ll.level == LogLevel.WARN:
            ll.score = 5.0
        elif ll.is_stack_trace:
            ll.score = 7.0
        elif ll.is_separator:
            ll.score = 3.0
        elif ll.level == LogLevel.INFO:
            ll.score = 1.0
        else:
            ll.score = 0.5

        result.append(ll)

    return result


def select_lines(
    log_lines: list[LogLine],
    max_errors: int = 10,
    error_context: int = 3,
    max_warnings: int = 5,
    max_traces: int = 3,
    trace_max_lines: int = 20,
    keep_summary: bool = True,
    max_total: int = 100,
    keep_tail: int = 20,
) -> tuple[list[LogLine], int]:
    """Select which lines to keep.

    Returns (selected_lines, total_dropped).
    """
    total = len(log_lines)
    if total <= max_total:
        return log_lines, 0

    kept: set[int] = set()

    # Keep all errors with context
    error_count = 0
    for ll in log_lines:
        if ll.level == LogLevel.ERROR and error_count < max_errors:
            kept.add(ll.line_number)
            error_count += 1
            # Add context lines around
            for offset in range(1, error_context + 1):
                if ll.line_number - offset >= 0:
                    kept.add(ll.line_number - offset)
                if ll.line_number + offset < total:
                    kept.add(ll.line_number + offset)

    # Keep summaries
    if keep_summary:
        for ll in log_lines:
            if ll.is_summary:
                kept.add(ll.line_number)

    # Keep first N stack traces (first trace_max_lines each)
    trace_count = 0
    i = 0
    while i < total and trace_count < max_traces:
        if log_lines[i].is_stack_trace:
            # Find the start of this trace
            trace_start = i
            while trace_start > 0 and log_lines[trace_start - 1].is_stack_trace:
                trace_start -= 1
            # Keep trace_start through trace_start + trace_max_lines
            for j in range(trace_start, min(trace_start + trace_max_lines, total)):
                if log_lines[j].is_stack_trace:
                    kept.add(j)
                else:
                    break
            trace_count += 1
            # Skip to end of this trace
            while i < total and log_lines[i].is_stack_trace:
                i += 1
        else:
            i += 1

    # Keep warnings (deduplicated)
    seen_warnings: set[str] = set()
    warning_count = 0
    for ll in log_lines:
        if ll.level == LogLevel.WARN and warning_count < max_warnings:
            norm = _normalize_for_dedup(ll.content)
            if norm not in seen_warnings:
                seen_warnings.add(norm)
                kept.add(ll.line_number)
                warning_count += 1

    # Keep tail (last N lines)
    for i in range(max(0, total - keep_tail), total):
        kept.add(i)

    # Keep separators
    for ll in log_lines:
        if ll.is_separator:
            kept.add(ll.line_number)

    # If under max_total, fill with highest-scoring remaining
    if len(kept) < max_total:
        remaining = sorted(
            [ll for ll in log_lines if ll.line_number not in kept],
            key=lambda x: -x.score,
        )
        for ll in remaining:
            if len(kept) >= max_total:
                break
            kept.add(ll.line_number)

    # Sort and return
    sorted_kept = sorted(kept)
    selected = [log_lines[i] for i in sorted_kept if i < total]
    dropped = total - len(selected)

    return selected, dropped


def dedupe_consecutive(lines: list[LogLine]) -> list[LogLine]:
    """Deduplicate consecutive repeated lines → [repeated N times]."""
    if not lines:
        return lines

    result: list[LogLine] = []
    i = 0
    while i < len(lines):
        current = lines[i]
        count = 1
        norm_current = _normalize_for_dedup(current.content)
        j = i + 1
        while j < len(lines):
            if _normalize_for_dedup(lines[j].content) == norm_current:
                count += 1
                j += 1
            else:
                break

        if count > 2:
            # Replace repeated lines with a marker
            result.append(current)
            marker = LogLine(
                line_number=current.line_number,
                content=f"  [... repeated {count - 1} more times ...]",
                level=LogLevel.INFO,
            )
            result.append(marker)
        else:
            result.append(current)
            if count == 2:
                result.append(lines[i + 1])

        i = j

    return result


def log_compress(
    content: str,
    max_errors: int = 10,
    max_warnings: int = 5,
    max_total: int = 100,
    enable_ccr: bool = True,
    min_for_ccr: int = 50,
) -> str:
    """Compress log/build output.

    Args:
        content: Raw log output.
        max_errors: Max error lines to keep (with context).
        max_warnings: Max unique warnings to keep.
        max_total: Max total lines in output.
        enable_ccr: Emit CCR marker for dropped content.
        min_for_ccr: Minimum original lines before CCR kicks in.

    Returns:
        Compressed log output.
    """
    log_lines = parse_lines(content)
    total = len(log_lines)

    if total == 0:
        return content

    selected, dropped = select_lines(
        log_lines,
        max_errors=max_errors,
        max_warnings=max_warnings,
        max_total=max_total,
    )

    # Dedupe consecutive repeated lines
    selected = dedupe_consecutive(selected)

    output = "\n".join(ll.content for ll in selected)

    # Add CCR marker
    if enable_ccr and dropped > 0 and total >= min_for_ccr:
        h = store_original(content)
        marker = make_marker(h, dropped)
        output += f"\n{marker}"

    return output


if __name__ == "__main__":
    content = sys.stdin.read()
    result = log_compress(content)
    print(result)
