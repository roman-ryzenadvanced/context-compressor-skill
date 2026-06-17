#!/usr/bin/env python3
"""
CCR (Compress-Cache-Retrieve) Store — Reversible compression.

When compression drops content (lossy), a marker is emitted so the
original can be retrieved on demand. Originals are cached locally.

Marker format:
  <<ccr:HASH>>
  <<ccr:HASH,N_rows_offloaded>>
  [N items compressed ... hash=HASH]

Inspired by Headroom's CCR system.
https://github.com/chopratejas/headroom
"""

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

# Default cache location — configurable via CCR_STORE_DIR env var
_DEFAULT_STORE = Path(os.environ.get("CCR_STORE_DIR", Path.home() / ".cache" / "ccr-store"))
_TTL_SECONDS = 3600 * 24 * 7  # 7 days


def _short_hash(content: str) -> str:
    """Compute a short hash for content (12 hex chars)."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:12]


def store_original(content: str, store_dir: Path | None = None) -> str:
    """Store original content and return its hash.

    Args:
        content: The original uncompressed content.
        store_dir: Override the default store directory.

    Returns:
        A 12-character hash string for retrieval.
    """
    store = store_dir or _DEFAULT_STORE
    store.mkdir(parents=True, exist_ok=True)
    h = _short_hash(content)
    meta = {
        "hash": h,
        "stored_at": time.time(),
        "size": len(content),
    }
    (store / f"{h}.meta").write_text(json.dumps(meta), encoding="utf-8")
    (store / f"{h}.orig").write_text(content, encoding="utf-8")
    return h


def retrieve_original(h: str, store_dir: Path | None = None) -> str | None:
    """Retrieve original content by hash.

    Returns None if the hash is not found or has expired.
    """
    store = store_dir or _DEFAULT_STORE
    meta_path = store / f"{h}.meta"
    orig_path = store / f"{h}.orig"
    if not orig_path.exists():
        return None
    # Check TTL
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if time.time() - meta.get("stored_at", 0) > _TTL_SECONDS:
                # Expired — clean up
                orig_path.unlink(missing_ok=True)
                meta_path.unlink(missing_ok=True)
                return None
        except Exception:
            pass
    return orig_path.read_text(encoding="utf-8")


def make_marker(h: str, rows_offloaded: int = 0) -> str:
    """Create a CCR marker string."""
    if rows_offloaded:
        return f"<<ccr:{h},{rows_offloaded}_rows_offloaded>>"
    return f"<<ccr:{h}>>"


def extract_hash(marker: str) -> str | None:
    """Extract the hash from a CCR marker.

    Handles:
      <<ccr:abc123>>
      <<ccr:abc123,5_rows_offloaded>>
      [N items compressed ... hash=abc123]
    """
    import re
    m = re.search(r"<<ccr:([a-f0-9]+)", marker)
    if m:
        return m.group(1)
    m = re.search(r"hash=([a-f0-9]+)", marker)
    if m:
        return m.group(1)
    return None


def stats(store_dir: Path | None = None) -> dict[str, Any]:
    """Return store statistics."""
    store = store_dir or _DEFAULT_STORE
    if not store.exists():
        return {"entries": 0, "total_size_bytes": 0}
    entries = 0
    total_size = 0
    for f in store.glob("*.orig"):
        entries += 1
        total_size += f.stat().st_size
    return {"entries": entries, "total_size_bytes": total_size}


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: ccr_store.py store|retrieve|stats <args>")
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == "store":
        content = sys.stdin.read()
        h = store_original(content)
        print(h)
    elif cmd == "retrieve":
        if len(sys.argv) < 3:
            print("Usage: ccr_store.py retrieve <hash>")
            sys.exit(1)
        original = retrieve_original(sys.argv[2])
        if original is None:
            print(f"[not found or expired: {sys.argv[2]}]", file=sys.stderr)
            sys.exit(1)
        print(original)
    elif cmd == "stats":
        print(json.dumps(stats(), indent=2))
    else:
        print(f"Unknown command: {cmd}")
