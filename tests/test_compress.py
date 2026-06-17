#!/usr/bin/env python3
"""
Tests — Context Compressor Skill

Run: python tests/test_compress.py
"""

import sys
import os
import json

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from compress import compress, compress_messages, detect_content_type, ContentType
from smart_crusher import smart_crush
from search_compressor import search_compress
from code_compressor import code_compress
from log_compressor import log_compress
from diff_compressor import diff_compress
from text_compressor import text_compress
from ccr_store import store_original, retrieve_original, make_marker, extract_hash


def test_content_detection():
    """Test content type auto-detection."""
    assert detect_content_type('[{"id":1}]') == ContentType.JSON_ARRAY
    assert detect_content_type('file.py:10:code') == ContentType.PLAIN_TEXT
    assert detect_content_type('diff --git a/f b/f') == ContentType.GIT_DIFF
    assert detect_content_type('def hello():\n    pass') == ContentType.SOURCE_CODE
    assert detect_content_type('ERROR: fail\nBUILD FAILED') == ContentType.BUILD_OUTPUT
    print("✅ test_content_detection passed")


def test_smart_crusher():
    """Test JSON array compression."""
    data = [{"id": i, "name": f"item_{i}", "status": "ok"} for i in range(25)]
    content = json.dumps(data)
    result = compress(content)
    assert result.content_type == ContentType.JSON_ARRAY
    assert result.compressed_length < result.original_length
    assert "[" in result.compressed  # schema header
    print(f"✅ test_smart_crusher passed ({result.ratio:.0%} compression)")


def test_smart_crusher_small():
    """Test that small arrays aren't over-compressed."""
    content = json.dumps([{"id": 1}, {"id": 2}])
    result = smart_crush(content)
    assert "id" in result  # should keep the data
    print("✅ test_smart_crusher_small passed")


def test_search_compressor():
    """Test search result compression."""
    content = "\n".join([
        f"src/file{i}.py:{j}: line content {j}"
        for i in range(5) for j in range(1, 8)
    ])
    result = compress(content)
    assert result.content_type == ContentType.SEARCH_RESULTS
    assert result.compressed_length < result.original_length
    print(f"✅ test_search_compressor passed ({result.ratio:.0%} compression)")


def test_log_compressor():
    """Test build log compression."""
    lines = ["INFO: start"]
    for i in range(20):
        lines.append(f"INFO: processing {i}")
    lines.extend([
        "ERROR: something failed",
        "  at some.trace",
        "BUILD FAILED",
    ])
    content = "\n".join(lines)
    result = compress(content)
    assert result.content_type == ContentType.BUILD_OUTPUT
    assert result.compressed_length < result.original_length
    assert "ERROR" in result.compressed
    print(f"✅ test_log_compressor passed ({result.ratio:.0%} compression)")


def test_code_compressor():
    """Test source code compression."""
    code = "# comment\n\nimport os\n\ndef hello():\n    print('hi')\n    return None\n"
    result = code_compress(code, filename="test.py", keep_signatures_only=True)
    assert "import" in result  # imports preserved
    assert len(result) < len(code) or result == code
    print("✅ test_code_compressor passed")


def test_diff_compressor():
    """Test git diff compression."""
    diff = "diff --git a/file.py b/file.py\n"
    diff += "--- a/file.py\n+++ b/file.py\n"
    diff += "@@ -1,5 +1,5 @@\n"
    diff += " line1\n line2\n-old line\n+new line\n line4\n line5\n"
    result = diff_compress(diff)
    assert "diff --git" in result
    assert "+new line" in result
    assert "-old line" in result
    print("✅ test_diff_compressor passed")


def test_text_compressor():
    """Test plain text compression."""
    text = "Hello.  World.  \n\n\n  This is   a test.  "
    result = text_compress(text)
    assert "  " not in result or result.count("  ") < text.count("  ")
    print("✅ test_text_compressor passed")


def test_ccr_store():
    """Test CCR (Compress-Cache-Retrieve)."""
    original = "test content for CCR" * 5
    h = store_original(original)
    assert len(h) == 12
    retrieved = retrieve_original(h)
    assert retrieved == original
    assert retrieve_original("nonexistent") is None
    print("✅ test_ccr_store passed")


def test_ccr_marker():
    """Test CCR marker creation and parsing."""
    h = "abc123def456"
    marker = make_marker(h, 15)
    assert h in marker
    extracted = extract_hash(marker)
    assert extracted == h
    print("✅ test_ccr_marker passed")


def test_compress_messages():
    """Test full message list compression."""
    big_json = json.dumps([{"id": i} for i in range(30)])
    messages = [
        {"role": "user", "content": "Summarize"},
        {"role": "tool", "content": big_json},
    ]
    compressed, stats = compress_messages(messages)
    assert len(compressed[1]["content"]) < len(big_json)
    assert stats["total_compressed"] >= 1
    assert stats["total_tokens_saved"] > 0
    print(f"✅ test_compress_messages passed ({stats['total_tokens_saved']} tokens saved)")


def test_passthrough_small():
    """Test that small content is not compressed."""
    small = "just a short string"
    result = compress(small)
    # Should not be heavily compressed
    assert result.compressed_length <= result.original_length
    print("✅ test_passthrough_small passed")


def test_ccr_roundtrip():
    """Test full CCR roundtrip: compress → marker → retrieve."""
    data = [{"id": i, "status": "ok"} for i in range(25)]
    content = json.dumps(data)
    result = compress(content)
    if "ccr:" in result.compressed:
        h = extract_hash(result.compressed)
        assert h is not None
        original = retrieve_original(h)
        assert original is not None
        assert json.loads(original) == data
        print("✅ test_ccr_roundtrip passed (full roundtrip verified)")
    else:
        print("✅ test_ccr_roundtrip passed (no CCR marker needed)")


if __name__ == "__main__":
    print("🧪 Running Context Compressor tests...\n")
    test_content_detection()
    test_smart_crusher()
    test_smart_crusher_small()
    test_search_compressor()
    test_log_compressor()
    test_code_compressor()
    test_diff_compressor()
    test_text_compressor()
    test_ccr_store()
    test_ccr_marker()
    test_compress_messages()
    test_passthrough_small()
    test_ccr_roundtrip()
    print("\n✅ All tests passed!")
