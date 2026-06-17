#!/usr/bin/env python3
"""
DiffCompressor — Git diff output compressor.

Compresses unified diff output by:
1. Limiting context lines per hunk (default 2)
2. Limiting hunks per file (default 10)
3. Limiting total files (default 20)
4. Always keeping additions and deletions
5. Emitting CCR markers for dropped hunks

Inspired by Headroom's DiffCompressor.
https://github.com/chopratejas/headroom
"""

import re
import sys
from ccr_store import make_marker, store_original

_DIFF_HEADER = re.compile(r"^(diff --git|--- a/|\+\+\+ b/|@@ )")
_HUNK_HEADER = re.compile(r"^@@ -(\d+),?\d* \+(\d+),?\d* @@")
_CONTEXT_LINE = re.compile(r"^ ")
_ADDITION_LINE = re.compile(r"^\+")
_DELETION_LINE = re.compile(r"^-")


def parse_diff(content: str) -> list[dict]:
    """Parse a unified diff into structured hunks per file.

    Returns a list of file dicts:
    [{"file": "path", "hunks": [{"header": "@@ ...", "lines": [...]}]}]
    """
    files = []
    current_file = None
    current_hunk = None

    for line in content.splitlines():
        if line.startswith("diff --git"):
            if current_hunk and current_file:
                current_file["hunks"].append(current_hunk)
                current_hunk = None
            if current_file:
                files.append(current_file)
            current_file = {"file": "", "header_lines": [line], "hunks": []}
        elif current_file is None:
            current_file = {"file": "", "header_lines": [line], "hunks": []}
        elif line.startswith("--- ") or line.startswith("+++ "):
            current_file["header_lines"].append(line)
            if line.startswith("+++ b/"):
                current_file["file"] = line[6:]
        elif _HUNK_HEADER.match(line):
            if current_hunk:
                current_file["hunks"].append(current_hunk)
            current_hunk = {"header": line, "lines": []}
        elif current_hunk is not None:
            current_hunk["lines"].append(line)

    if current_hunk and current_file:
        current_file["hunks"].append(current_hunk)
    if current_file:
        files.append(current_file)

    return files


def compress_hunk(lines: list[str], max_context: int = 2) -> list[str]:
    """Compress a single hunk by limiting context lines.

    Always keeps additions (+) and deletions (-).
    Limits context ( ) lines to max_context around each change.
    """
    result = []
    context_count = 0
    last_was_change = False

    for line in lines:
        if _ADDITION_LINE.match(line) or _DELETION_LINE.match(line):
            result.append(line)
            context_count = 0
            last_was_change = True
        elif _CONTEXT_LINE.match(line):
            if context_count < max_context or not last_was_change:
                result.append(line)
                context_count += 1
            # Skip excess context
        else:
            result.append(line)

    return result


def diff_compress(
    content: str,
    max_context: int = 2,
    max_hunks_per_file: int = 10,
    max_files: int = 20,
    enable_ccr: bool = True,
    min_lines_for_ccr: int = 50,
) -> str:
    """Compress a git diff.

    Args:
        content: Raw git diff output.
        max_context: Max context lines around each change.
        max_hunks_per_file: Max hunks to keep per file.
        max_files: Max files to show.
        enable_ccr: Emit CCR marker for dropped content.
        min_lines_for_ccr: Minimum original lines before CCR.

    Returns:
        Compressed diff.
    """
    files = parse_diff(content)
    if not files:
        return content

    original_lines = len(content.splitlines())

    # Limit files
    if len(files) > max_files:
        files = files[:max_files]

    result_lines = []
    total_hunks_dropped = 0

    for f in files:
        result_lines.extend(f["header_lines"])

        # Limit hunks per file
        hunks = f["hunks"]
        if len(hunks) > max_hunks_per_file:
            total_hunks_dropped += len(hunks) - max_hunks_per_file
            hunks = hunks[:max_hunks_per_file]

        for hunk in hunks:
            result_lines.append(hunk["header"])
            compressed = compress_hunk(hunk["lines"], max_context)
            result_lines.extend(compressed)

    output = "\n".join(result_lines)

    # Add CCR marker
    if enable_ccr and (total_hunks_dropped > 0 or original_lines >= min_lines_for_ccr):
        if len(output) < len(content) * 0.7:
            h = store_original(content)
            marker = make_marker(h, total_hunks_dropped)
            output += f"\n{marker}"

    return output


if __name__ == "__main__":
    content = sys.stdin.read()
    result = diff_compress(content)
    print(result)
