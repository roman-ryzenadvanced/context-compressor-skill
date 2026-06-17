#!/usr/bin/env python3
"""
ContentRouter — Auto-detect content type and route to the best compressor.

Detects: JSON arrays, source code, search results, build logs, git diffs,
and plain text. Routes each to the appropriate compressor.

This is the main entry point for compression. Agents and tools should
call compress(content) to get optimal compression automatically.

Inspired by Headroom's ContentRouter.
https://github.com/chopratejas/headroom
"""

import json
import re
import sys
from enum import Enum
from dataclasses import dataclass

from smart_crusher import smart_crush
from search_compressor import search_compress
from code_compressor import code_compress
from log_compressor import log_compress
from diff_compressor import diff_compress
from text_compressor import text_compress
from ccr_store import store_original


class ContentType(Enum):
    JSON_ARRAY = "json_array"
    SOURCE_CODE = "source_code"
    SEARCH_RESULTS = "search_results"
    BUILD_OUTPUT = "build_output"
    GIT_DIFF = "git_diff"
    PLAIN_TEXT = "text"


@dataclass
class CompressionResult:
    """Result of a compression operation."""
    compressed: str
    original_length: int
    compressed_length: int
    content_type: ContentType
    ratio: float
    tokens_saved_estimate: int

    @property
    def was_compressed(self) -> bool:
        return self.compressed_length < self.original_length


# Detection patterns
_SEARCH_PATTERN = re.compile(r"^[^:\s]+:\d+:", re.M)
_DIFF_PATTERN = re.compile(r"^(diff --git|--- a/|\+\+\+ b/|@@ )", re.M)

_CODE_KEYWORDS = {
    "python": [r"^\s*(def |class |import |from |async def )", r"^\s*if __name__"],
    "javascript": [r"^\s*(function |const |let |var |class |import |export )"],
    "go": [r"^\s*(func |package |type )"],
    "rust": [r"^\s*(fn |impl |use |pub |struct )"],
}

_LOG_KEYWORDS = [
    r"\b(ERROR|FAIL|FATAL|CRITICAL)\b",
    r"\b(WARN|WARNING)\b",
    r"\b(INFO|DEBUG)\b",
    r"^\s*\d{4}-\d{2}-\d{2}",
    r"Traceback \(most recent call last\)",
    r"^\s*PASSED|^\s*FAILED",
    r"^npm ERR!|^yarn error|^cargo error",
]


def detect_content_type(content: str) -> ContentType:
    """Detect the type of content for routing.

    Args:
        content: The content to analyze.

    Returns:
        The detected ContentType.
    """
    stripped = content.strip()
    if not stripped:
        return ContentType.PLAIN_TEXT

    # Check JSON array first (highest confidence)
    if stripped.startswith("[") or stripped.startswith("{"):
        try:
            data = json.loads(stripped)
            if isinstance(data, list):
                return ContentType.JSON_ARRAY
        except (json.JSONDecodeError, ValueError):
            pass

    # Check git diff
    if _DIFF_PATTERN.search(stripped):
        return ContentType.GIT_DIFF

    # Check search results (file:line: format)
    search_matches = len(_SEARCH_PATTERN.findall(stripped))
    if search_matches >= 5:
        return ContentType.SEARCH_RESULTS

    # Check source code
    for lang, patterns in _CODE_KEYWORDS.items():
        for p in patterns:
            if re.search(p, stripped, re.M):
                return ContentType.SOURCE_CODE

    # Check build/log output
    log_score = sum(1 for p in _LOG_KEYWORDS if re.search(p, stripped, re.M | re.I))
    if log_score >= 2:
        return ContentType.BUILD_OUTPUT

    return ContentType.PLAIN_TEXT


def compress(
    content: str,
    content_type: ContentType | None = None,
    enable_ccr: bool = True,
    **kwargs,
) -> CompressionResult:
    """Compress content using the optimal strategy.

    Auto-detects content type if not specified, then routes to the
    appropriate compressor.

    Args:
        content: The content to compress.
        content_type: Override auto-detection.
        enable_ccr: Enable CCR (reversible compression with retrieval).
        **kwargs: Pass-through options to the specific compressor.

    Returns:
        CompressionResult with compressed content and stats.
    """
    if content_type is None:
        content_type = detect_content_type(content)

    original_length = len(content)

    # Route to appropriate compressor
    if content_type == ContentType.JSON_ARRAY:
        compressed = smart_crush(content, enable_ccr=enable_ccr, **kwargs)
    elif content_type == ContentType.SEARCH_RESULTS:
        compressed = search_compress(content, enable_ccr=enable_ccr, **kwargs)
    elif content_type == ContentType.SOURCE_CODE:
        compressed = code_compress(content, enable_ccr=enable_ccr, **kwargs)
    elif content_type == ContentType.BUILD_OUTPUT:
        compressed = log_compress(content, enable_ccr=enable_ccr, **kwargs)
    elif content_type == ContentType.GIT_DIFF:
        compressed = diff_compress(content, enable_ccr=enable_ccr, **kwargs)
    else:
        compressed = text_compress(content, **kwargs)

    compressed_length = len(compressed)
    ratio = compressed_length / original_length if original_length > 0 else 1.0
    # Rough token estimate: 1 token ≈ 4 chars
    tokens_saved = max(0, (original_length - compressed_length) // 4)

    return CompressionResult(
        compressed=compressed,
        original_length=original_length,
        compressed_length=compressed_length,
        content_type=content_type,
        ratio=ratio,
        tokens_saved_estimate=tokens_saved,
    )


def compress_messages(
    messages: list[dict],
    enable_ccr: bool = True,
    min_length: int = 500,
) -> tuple[list[dict], dict]:
    """Compress tool outputs in a list of LLM messages.

    This is the API that agents and LLM clients should call before
    sending messages to the model.

    Args:
        messages: List of message dicts with 'role' and 'content' keys.
        enable_ccr: Enable reversible compression.
        min_length: Minimum content length to compress (skip small outputs).

    Returns:
        (compressed_messages, stats_dict)
    """
    compressed_messages = []
    stats = {
        "total_compressed": 0,
        "total_tokens_saved": 0,
        "by_type": {},
    }

    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")

        # Only compress tool outputs and large user content
        if role == "tool" and isinstance(content, str) and len(content) > min_length:
            result = compress(content, enable_ccr=enable_ccr)
            if result.was_compressed:
                content = result.compressed
                stats["total_compressed"] += 1
                stats["total_tokens_saved"] += result.tokens_saved_estimate
                ct = result.content_type.value
                stats["by_type"][ct] = stats["by_type"].get(ct, 0) + 1

        compressed_messages.append({**msg, "content": content})

    return compressed_messages, stats


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Compress content to save tokens. Reads from stdin."
    )
    parser.add_argument("--type", choices=[t.value for t in ContentType],
                        help="Override content type detection")
    parser.add_argument("--no-ccr", action="store_true",
                        help="Disable CCR (reversible compression)")
    parser.add_argument("--json", action="store_true",
                        help="Output JSON with stats instead of just compressed content")
    args = parser.parse_args()

    content = sys.stdin.read()
    ct = ContentType(args.type) if args.type else None
    result = compress(content, content_type=ct, enable_ccr=not args.no_ccr)

    if args.json:
        print(json.dumps({
            "compressed": result.compressed,
            "original_length": result.original_length,
            "compressed_length": result.compressed_length,
            "content_type": result.content_type.value,
            "ratio": round(result.ratio, 4),
            "tokens_saved": result.tokens_saved_estimate,
        }, indent=2))
    else:
        print(result.compressed)
        print(f"\n--- {result.content_type.value} | {result.original_length}→{result.compressed_length} chars | {result.ratio:.1%} | ~{result.tokens_saved_estimate} tokens saved ---",
              file=sys.stderr)
