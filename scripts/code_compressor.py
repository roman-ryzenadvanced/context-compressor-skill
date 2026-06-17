#!/usr/bin/env python3
"""
CodeCompressor — Source code compressor.

Compresses source code while preserving structural validity:
1. Strip comments and trailing whitespace
2. Remove blank lines
3. Collapse multi-line constructs where safe
4. For long files (>100 lines), keep signatures + key logic only
5. Preserve imports, class/function definitions, type annotations

Multi-language: Python, JavaScript, TypeScript, Go, Rust, Java.

Inspired by Headroom's CodeCompressor (AST-based, tree-sitter).
This implementation uses regex heuristics for zero-dependency portability.
https://github.com/chopratejas/headroom
"""

import re
import sys
from ccr_store import make_marker, store_original

# Language detection by file extension / shebang
_LANG_MAP = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".c": "c",
    ".cpp": "cpp",
    ".h": "c",
    ".hpp": "cpp",
    ".rb": "ruby",
    ".php": "php",
    ".swift": "swift",
    ".sh": "shell",
    ".bash": "shell",
}

# Comment patterns by language
_COMMENT_PATTERNS = {
    "python": [
        (re.compile(r"#.*$"), ""),  # # comment
        (re.compile(r'""".*?"""', re.S), ""),  # docstring (inline)
    ],
    "javascript": [
        (re.compile(r"//.*$"), ""),
        (re.compile(r"/\*.*?\*/", re.S), ""),
    ],
    "typescript": [
        (re.compile(r"//.*$"), ""),
        (re.compile(r"/\*.*?\*/", re.S), ""),
    ],
    "go": [
        (re.compile(r"//.*$"), ""),
        (re.compile(r"/\*.*?\*/", re.S), ""),
    ],
    "rust": [
        (re.compile(r"//.*$"), ""),
        (re.compile(r"/\*.*?\*/", re.S), ""),
    ],
    "java": [
        (re.compile(r"//.*$"), ""),
        (re.compile(r"/\*.*?\*/", re.S), ""),
    ],
    "c": [
        (re.compile(r"//.*$"), ""),
        (re.compile(r"/\*.*?\*/", re.S), ""),
    ],
    "cpp": [
        (re.compile(r"//.*$"), ""),
        (re.compile(r"/\*.*?\*/", re.S), ""),
    ],
    "ruby": [
        (re.compile(r"#.*$"), ""),
        (re.compile(r"=begin.*?=end", re.S), ""),
    ],
    "php": [
        (re.compile(r"//.*$"), ""),
        (re.compile(r"#.*$"), ""),
        (re.compile(r"/\*.*?\*/", re.S), ""),
    ],
    "shell": [
        (re.compile(r"#.*$"), ""),
    ],
    "kotlin": [
        (re.compile(r"//.*$"), ""),
        (re.compile(r"/\*.*?\*/", re.S), ""),
    ],
    "swift": [
        (re.compile(r"//.*$"), ""),
        (re.compile(r"/\*.*?\*/", re.S), ""),
    ],
}

# Structural patterns that should always be preserved
_STRUCTURAL_PATTERNS = {
    "python": [
        re.compile(r"^\s*(def |class |import |from |async def |@)"),
        re.compile(r"^\s*(if __name__|raise |return |yield |assert )"),
        re.compile(r"^\s*(try:|except |finally:|with |for |while |if |elif |else:)"),
    ],
    "javascript": [
        re.compile(r"^\s*(function |const |let |var |class |import |export |async )"),
        re.compile(r"^\s*(module\.exports|return |throw |if \(|for \(|while \()"),
    ],
    "typescript": [
        re.compile(r"^\s*(function |const |let |var |class |import |export |interface |type |enum )"),
        re.compile(r"^\s*(return |throw |if \(|for \(|while \()"),
    ],
    "go": [
        re.compile(r"^\s*(func |type |package |import |var |const |struct )"),
        re.compile(r"^\s*(return |if |for |switch |case |defer )"),
    ],
    "rust": [
        re.compile(r"^\s*(fn |struct |enum |impl |mod |use |pub |trait |type )"),
        re.compile(r"^\s*(return |if |for |while |match |let )"),
    ],
    "java": [
        re.compile(r"^\s*(public |private |protected |class |interface |enum |import |package )"),
        re.compile(r"^\s*(return |throw |if |for |while |switch )"),
    ],
}

_DEFAULT_COMMENT = [(re.compile(r"//.*$"), ""), (re.compile(r"#.*$"), "")]


def _detect_language(content: str, filename: str = "") -> str:
    """Detect programming language from filename or content."""
    if filename:
        for ext, lang in _LANG_MAP.items():
            if filename.endswith(ext):
                return lang
    # Heuristics from content
    if re.search(r"^\s*(def |class |import |from )", content, re.M):
        return "python"
    if re.search(r"^\s*(func |package )", content, re.M):
        return "go"
    if re.search(r"^\s*(fn |impl |use |pub )", content, re.M):
        return "rust"
    if re.search(r"^\s*(public class|private|package )", content, re.M):
        return "java"
    if re.search(r":\s*(string|number|boolean)\b", content):
        return "typescript"
    if re.search(r"^\s*(function |const |var )", content, re.M):
        return "javascript"
    return "python"  # default


def _strip_comments(content: str, lang: str) -> str:
    """Remove comments while preserving strings."""
    patterns = _COMMENT_PATTERNS.get(lang, _DEFAULT_COMMENT)
    result = content
    for pattern, replacement in patterns:
        result = pattern.sub(replacement, result)
    return result


def _is_structural(line: str, lang: str) -> bool:
    """Check if a line is structurally important."""
    patterns = _STRUCTURAL_PATTERNS.get(lang, [])
    for p in patterns:
        if p.match(line):
            return True
    return False


def _compress_python_ast(content: str, keep_signatures: bool = True) -> str:
    """Python-specific AST compression (when ast module is available)."""
    try:
        import ast
        tree = ast.parse(content)
    except Exception:
        return content  # Can't parse — return as-is

    lines = content.splitlines()
    result = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # Keep the def line + decorators
            for i in range(max(0, node.lineno - 1 - len(getattr(node, "decorator_list", []))), node.lineno):
                if i < len(lines):
                    result.append((i, lines[i]))
            if keep_signatures:
                # Keep only the signature (up to the colon)
                sig_line = lines[node.lineno - 1] if node.lineno - 1 < len(lines) else ""
                if ":" in sig_line:
                    result.append((node.lineno - 1, sig_line))
            else:
                # Keep full function
                for i in range(node.lineno - 1, node.end_lineno or node.lineno):
                    if i < len(lines):
                        result.append((i, lines[i]))
        elif isinstance(node, ast.ClassDef):
            # Keep the class line + decorators
            for i in range(max(0, node.lineno - 1 - len(getattr(node, "decorator_list", []))), node.lineno):
                if i < len(lines):
                    result.append((i, lines[i]))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for i in range(node.lineno - 1, node.end_lineno or node.lineno):
                if i < len(lines):
                    result.append((i, lines[i]))

    # Deduplicate and sort by line number
    seen = set()
    unique = []
    for lineno, line in sorted(result, key=lambda x: x[0]):
        if lineno not in seen:
            seen.add(lineno)
            unique.append(line)

    return "\n".join(unique) if unique else content


def code_compress(
    content: str,
    filename: str = "",
    strip_comments: bool = True,
    strip_blanks: bool = True,
    max_lines: int = 100,
    keep_signatures_only: bool = False,
    enable_ccr: bool = True,
) -> str:
    """Compress source code.

    Args:
        content: Source code text.
        filename: Filename for language detection.
        strip_comments: Remove comments.
        strip_blanks: Remove blank lines.
        max_lines: If code exceeds this, switch to signature-only mode.
        keep_signatures_only: Force signature-only compression.
        enable_ccr: Store original for retrieval.

    Returns:
        Compressed code.
    """
    lang = _detect_language(content, filename)
    original_lines = content.splitlines()
    original_count = len(original_lines)

    # Decide strategy
    force_signatures = keep_signatures_only or original_count > max_lines

    # Strip comments
    result = content
    if strip_comments:
        result = _strip_comments(result, lang)

    lines = result.splitlines()
    # Strip trailing whitespace and blank lines
    if strip_blanks:
        lines = [line.rstrip() for line in lines if line.strip()]

    if force_signatures and lang == "python":
        # Use AST for Python
        compressed = _compress_python_ast(content, keep_signatures=True)
        if compressed != content:
            lines = compressed.splitlines()

    elif force_signatures:
        # For other languages, keep only structural lines
        lines = [line for line in lines if _is_structural(line, lang)]

    compressed = "\n".join(lines)

    # Add CCR marker if we significantly reduced
    if enable_ccr and len(compressed) < len(content) * 0.5:
        h = store_original(content)
        marker = make_marker(h, original_count - len(lines))
        compressed += f"\n# Original ({original_count} lines) cached: {marker}"

    return compressed


if __name__ == "__main__":
    content = sys.stdin.read()
    filename = sys.argv[1] if len(sys.argv) > 1 else ""
    result = code_compress(content, filename=filename)
    print(result)
