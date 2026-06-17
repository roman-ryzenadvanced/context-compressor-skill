#!/usr/bin/env python3
"""
TextCompressor — Plain text compressor.

Compresses plain text by:
1. Collapsing repeated whitespace
2. Removing filler words (optional, light-touch)
3. Keeping section headers + first sentence of each paragraph
4. Truncating to max_length if specified

Inspired by Headroom's Kompress compressor.
https://github.com/chopratejas/headroom
"""

import re
import sys

# Common filler phrases to trim (conservative — only clear waste)
_FILLER_PATTERNS = [
    (re.compile(r"\b(as you can see|it is worth noting that|it should be noted that)\b", re.I), ""),
    (re.compile(r"\b(in order to)\b", re.I), "to"),
    (re.compile(r"\b(due to the fact that)\b", re.I), "because"),
    (re.compile(r"\s{2,}"), " "),  # collapse whitespace
]


def text_compress(
    content: str,
    max_length: int = 0,
    keep_structure: bool = True,
    strip_filler: bool = True,
) -> str:
    """Compress plain text.

    Args:
        content: Plain text to compress.
        max_length: If >0, truncate to this many chars (at word boundary).
        keep_structure: Keep headers and first sentence of each paragraph.
        strip_filler: Remove common filler phrases.

    Returns:
        Compressed text.
    """
    result = content

    if strip_filler:
        for pattern, replacement in _FILLER_PATTERNS:
            result = pattern.sub(replacement, result)

    if keep_structure:
        lines = result.splitlines()
        compressed = []
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            # Keep headers (markdown-style or ALL CAPS short lines)
            if stripped.startswith("#") or (
                len(stripped) < 80 and stripped == stripped.upper() and stripped[-1:] not in ".!?"
            ):
                compressed.append(stripped)
            # Keep first sentence of paragraphs
            elif len(stripped) > 200:
                # Find first sentence boundary
                m = re.search(r"[.!?]\s", stripped)
                if m:
                    compressed.append(stripped[: m.end()].strip())
                else:
                    compressed.append(stripped[:200] + "...")
            else:
                compressed.append(stripped)
        result = "\n".join(compressed)

    # Collapse blank lines
    result = re.sub(r"\n{3,}", "\n\n", result)

    # Truncate if needed
    if max_length > 0 and len(result) > max_length:
        # Truncate at word boundary
        truncated = result[:max_length]
        last_space = truncated.rfind(" ")
        if last_space > max_length * 0.8:
            result = truncated[:last_space] + "..."
        else:
            result = truncated + "..."

    return result.strip()


if __name__ == "__main__":
    content = sys.stdin.read()
    result = text_compress(content)
    print(result)
