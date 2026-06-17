#!/usr/bin/env python3
"""
Demo — Context Compressor Skill

Shows all compressors in action with realistic examples.
Run: python examples/demo.py
"""

import sys
import os

# Add scripts to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from compress import compress, compress_messages, detect_content_type


def demo_smart_crusher():
    """JSON array compression demo."""
    print("=" * 60)
    print("📊 SmartCrusher — JSON Array Compression")
    print("=" * 60)

    import json
    data = [{"id": i, "name": f"item_{i}", "status": "error" if i % 5 == 0 else "ok",
             "metadata": {"created": "2026-06-17", "version": f"1.0.{i}"}}
            for i in range(25)]
    content = json.dumps(data, indent=2)

    print(f"\nBefore ({len(content)} chars):")
    print(content[:300] + "...")

    result = compress(content)
    print(f"\nAfter ({result.compressed_length} chars, {result.ratio:.0%}, ~{result.tokens_saved_estimate} tokens saved):")
    print(result.compressed[:400])
    print()


def demo_search_compressor():
    """Search results compression demo."""
    print("=" * 60)
    print("🔍 SearchCompressor — grep/ripgrep Results")
    print("=" * 60)

    lines = []
    for i in range(8):
        lines.extend([
            f"src/module{i}/app.py:{i*10+5}: def function_{i}():",
            f"src/module{i}/app.py:{i*10+10}:     x = {i}",
            f"src/module{i}/app.py:{i*10+15}:     return x",
            f"src/module{i}/app.py:{i*10+20}:     # TODO: fix this",
            f"src/module{i}/app.py:{i*10+25}:     pass",
            f"src/module{i}/utils.py:{i*5}: import os",
            f"src/module{i}/utils.py:{i*5+5}: def helper():",
        ])
    content = "\n".join(lines)

    print(f"\nBefore ({len(content)} chars, {content.count(chr(10))} lines)")
    result = compress(content)
    print(f"After ({result.compressed_length} chars, {result.ratio:.0%}):")
    print(result.compressed)
    print()


def demo_log_compressor():
    """Build log compression demo."""
    print("=" * 60)
    print("📋 LogCompressor — Build/Test Output")
    print("=" * 60)

    lines = ["INFO: Starting build"]
    for i in range(1, 15):
        lines.append(f"INFO: Compiling module{i}")
    lines.extend([
        "ERROR: Failed to compile module5 - syntax error in app.py:42",
        '  File "app.py", line 42',
        "    def broken(",
        "              ^",
        "SyntaxError: invalid syntax",
        "INFO: Continuing build",
        "INFO: Linking",
    ])
    for i in range(6):
        lines.append(f"WARNING: Deprecated function used in file{i}.py")
    lines.extend(["BUILD FAILED", "1 error, 6 warnings"])

    content = "\n".join(lines)
    print(f"\nBefore ({len(content)} chars, {len(lines)} lines)")
    result = compress(content)
    print(f"After ({result.compressed_length} chars, {result.ratio:.0%}):")
    print(result.compressed)
    print()


def demo_code_compressor():
    """Source code compression demo."""
    print("=" * 60)
    print("💻 CodeCompressor — Source Code")
    print("=" * 60)

    code = '''#!/usr/bin/env python3
"""Module docstring."""

import os
import sys
import json

# This is a comment
# Another comment

def hello_world(name="World"):
    """Say hello."""
    print(f"Hello, {name}!")
    return None

class Calculator:
    """A simple calculator."""
    
    def add(self, a, b):
        # Addition
        return a + b
    
    def subtract(self, a, b):
        return a - b
    
    def multiply(self, a, b):
        # Multiplication
        return a * b

# Main entry point
if __name__ == "__main__":
    calc = Calculator()
    print(calc.add(1, 2))
'''

    print(f"\nBefore ({len(code)} chars, {code.count(chr(10))} lines)")
    result = compress(code, keep_signatures_only=True)
    print(f"After ({result.compressed_length} chars, {result.ratio:.0%}):")
    print(result.compressed)
    print()


def demo_message_compression():
    """Full message list compression demo."""
    print("=" * 60)
    print("💬 compress_messages — LLM Message Compression")
    print("=" * 60)

    import json
    big_json = json.dumps([{"id": i, "data": f"record_{i}", "value": i * 100}
                          for i in range(50)])

    messages = [
        {"role": "user", "content": "Summarize these records"},
        {"role": "tool", "content": big_json},
    ]

    print(f"\nBefore: tool output = {len(big_json)} chars")
    compressed_msgs, stats = compress_messages(messages)
    print(f"After:  tool output = {len(compressed_msgs[1]['content'])} chars")
    print(f"Stats: {stats}")
    print()


def demo_ccr_retrieve():
    """CCR retrieval demo."""
    print("=" * 60)
    print("🔄 CCR — Compress-Cache-Retrieve")
    print("=" * 60)

    from ccr_store import store_original, retrieve_original, make_marker

    original = "This is the original content that will be compressed away.\n" * 10
    h = store_original(original)
    marker = make_marker(h, 10)

    print(f"\nOriginal: {len(original)} chars")
    print(f"Stored with hash: {h}")
    print(f"Marker: {marker}")

    retrieved = retrieve_original(h)
    print(f"Retrieved: {len(retrieved)} chars")
    print(f"Match: {retrieved == original}")
    print()


def demo_auto_detection():
    """Content type auto-detection demo."""
    print("=" * 60)
    print("🤖 ContentRouter — Auto-Detection")
    print("=" * 60)

    samples = {
        "JSON array": '[{"id":1},{"id":2},{"id":3}]',
        "Search results": "src/app.py:10:def hello():\nsrc/app.py:20:pass",
        "Build log": "ERROR: build failed\nWARNING: deprecated\nBUILD FAILED",
        "Git diff": "diff --git a/file.py b/file.py\n@@ -1,3 +1,3 @@",
        "Python code": "def hello():\n    print('hi')\n    return None",
        "Plain text": "This is just some plain text without any structure.",
    }

    for name, sample in samples.items():
        ct = detect_content_type(sample)
        print(f"  {name:20} → {ct.value}")
    print()


if __name__ == "__main__":
    demo_auto_detection()
    demo_smart_crusher()
    demo_search_compressor()
    demo_log_compressor()
    demo_code_compressor()
    demo_message_compression()
    demo_ccr_retrieve()

    print("=" * 60)
    print("✅ All demos complete!")
    print("=" * 60)
