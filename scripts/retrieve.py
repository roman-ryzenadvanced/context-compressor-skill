#!/usr/bin/env python3
"""
Retrieve — Fetch original uncompressed content by CCR hash.

When compression drops content, a marker like <<ccr:abc123>> is emitted.
This script retrieves the original from the local CCR store.

Usage:
    python retrieve.py <hash>
    echo "abc123" | python retrieve.py
"""

import sys
from ccr_store import retrieve_original, extract_hash


def main():
    if len(sys.argv) > 1:
        hash_or_marker = sys.argv[1]
    else:
        hash_or_marker = sys.stdin.read().strip()

    # Extract hash from marker if needed
    h = extract_hash(hash_or_marker) or hash_or_marker

    original = retrieve_original(h)
    if original is None:
        print(f"[not found or expired: {h}]", file=sys.stderr)
        sys.exit(1)
    sys.stdout.write(original)


if __name__ == "__main__":
    main()
