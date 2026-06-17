#!/usr/bin/env python3
"""
SearchCompressor — grep/ripgrep results compressor.

Compresses search output (file:line:content format) by:
1. Grouping matches by file (emit path once, then line:content rows)
2. Limiting matches per file (default 5, keep first + last)
3. Limiting total files (default 15) and total matches (default 30)
4. Boosting lines containing error keywords
5. Emitting CCR markers for dropped matches

Achieves 70-92% token savings on search results.

Inspired by Headroom's SearchCompressor.
https://github.com/chopratejas/headroom
"""

import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field

from ccr_store import make_marker, store_original

# Error keywords that boost a match's importance
_ERROR_KEYWORDS = {
    "error", "fail", "failed", "fatal", "critical", "panic",
    "exception", "traceback", "undefined", "null", "nan",
    "deprecated", "warning", "todo", "fixme", "hack",
}

# Patterns for parsing search results
# Matches: file:line:content  OR  file:line: content
_GREP_PATTERN = re.compile(r"^(.+?):(\d+):(.*)$")


@dataclass
class SearchMatch:
    """A single search match."""
    file: str
    line_number: int
    content: str
    score: float = 0.0


@dataclass
class FileMatches:
    """All matches in a single file."""
    file: str
    matches: list[SearchMatch] = field(default_factory=list)


def _score_match(content: str) -> float:
    """Score a match line by importance (higher = more important)."""
    score = 0.0
    lower = content.lower()
    for kw in _ERROR_KEYWORDS:
        if kw in lower:
            score += 10.0
    # Prefer lines with actual code (not blank/comments only)
    stripped = content.strip()
    if stripped and not stripped.startswith(("#", "//", "/*", "*")):
        score += 1.0
    return score


def parse_search_results(content: str) -> list[FileMatches]:
    """Parse grep/ripgrep output into structured matches."""
    files: dict[str, FileMatches] = {}
    for line in content.splitlines():
        m = _GREP_PATTERN.match(line)
        if m:
            filepath, lineno_str, content_part = m.groups()
            if filepath not in files:
                files[filepath] = FileMatches(file=filepath)
            files[filepath].matches.append(
                SearchMatch(
                    file=filepath,
                    line_number=int(lineno_str),
                    content=content_part,
                    score=_score_match(content_part),
                )
            )
    return list(files.values())


def select_matches(
    files: list[FileMatches],
    max_per_file: int = 5,
    max_files: int = 15,
    max_total: int = 30,
    always_keep_first: bool = True,
    always_keep_last: bool = True,
) -> tuple[list[FileMatches], int]:
    """Select which matches to keep.

    Returns (selected_files, total_dropped).
    """
    # Sort files by total score (highest first), then by name
    files_sorted = sorted(
        files,
        key=lambda f: (-sum(m.score for m in f.matches), f.file),
    )

    # Limit number of files
    selected_files = files_sorted[:max_files]

    total_dropped = 0
    result = []

    for fm in selected_files:
        matches = fm.matches
        if len(matches) <= max_per_file:
            result.append(fm)
            continue

        # Select matches: always keep first and last, fill by score
        kept: set[int] = set()
        if always_keep_first:
            kept.add(0)
        if always_keep_last:
            kept.add(len(matches) - 1)

        # Keep high-scoring matches
        scored = sorted(
            enumerate(matches),
            key=lambda x: -x[1].score,
        )
        for idx, _ in scored:
            if len(kept) >= max_per_file:
                break
            kept.add(idx)

        kept_sorted: list[int] = sorted(kept)
        dropped = len(matches) - len(kept_sorted)
        total_dropped += dropped

        result.append(FileMatches(
            file=fm.file,
            matches=[matches[i] for i in kept_sorted],
        ))

    # Limit total matches across all files
    total_matches = sum(len(fm.matches) for fm in result)
    if total_matches > max_total:
        # Trim lowest-scoring across all
        all_matches = []
        for fm in result:
            for m in fm.matches:
                all_matches.append(m)
        all_matches.sort(key=lambda m: -m.score)
        keep_set = set(id(m) for m in all_matches[:max_total])

        new_result = []
        for fm in result:
            kept = [m for m in fm.matches if id(m) in keep_set]
            if kept:
                new_result.append(FileMatches(file=fm.file, matches=kept))
        result = new_result

    return result, total_dropped


def format_output(files: list[FileMatches], group_by_file: bool = True) -> str:
    """Format selected matches into compressed output."""
    if not files:
        return ""
    lines = []
    if group_by_file:
        for fm in files:
            lines.append(f"── {fm.file} ──")
            for m in fm.matches:
                lines.append(f"  {m.line_number}: {m.content}")
    else:
        for fm in files:
            for m in fm.matches:
                lines.append(f"{fm.file}:{m.line_number}: {m.content}")
    return "\n".join(lines)


def search_compress(
    content: str,
    max_per_file: int = 5,
    max_files: int = 15,
    max_total: int = 30,
    enable_ccr: bool = True,
    min_for_ccr: int = 10,
) -> str:
    """Compress search results.

    Args:
        content: Raw grep/ripgrep output.
        max_per_file: Max matches to keep per file.
        max_files: Max files to show.
        max_total: Max total matches across all files.
        enable_ccr: Emit CCR marker for dropped matches.
        min_for_ccr: Minimum total matches before CCR kicks in.

    Returns:
        Compressed search results.
    """
    files = parse_search_results(content)
    if not files:
        return content

    total_original = sum(len(fm.matches) for fm in files)
    selected, dropped = select_matches(
        files,
        max_per_file=max_per_file,
        max_files=max_files,
        max_total=max_total,
    )

    output = format_output(selected, group_by_file=True)

    # Add CCR marker
    if enable_ccr and dropped > 0 and total_original >= min_for_ccr:
        h = store_original(content)
        marker = make_marker(h, dropped)
        output += f"\n{marker}"

    return output


if __name__ == "__main__":
    content = sys.stdin.read()
    result = search_compress(content)
    print(result)
