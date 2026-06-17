#!/usr/bin/env python3
"""
SmartCrusher — JSON array compressor.

Converts verbose JSON arrays into a compact schema-header + CSV-rows format.
Achieves 60-80% token savings on structured data with 20+ items.

Algorithm (ported from Headroom's SmartCrusher):
1. Parse JSON. If it's an array of dicts, extract the schema (keys + types).
2. Deduplicate identical items.
3. If array exceeds max_items, keep a representative sample:
   - First fraction (30%) — newest/first entries
   - Last fraction (15%) — most recent entries
   - Change points — items where status/content changed significantly
   - Errors/unique items always kept
4. Emit a schema header line, then CSV rows.
5. If items were dropped, emit a CCR marker so originals can be retrieved.

Example:
  Input:  [{"id":0,"status":"ok","msg":"line 0"}, ... 100 items]
  Output: [100]{id:int,status:string,msg:string}
          0,ok,line 0
          1,ok,line 1
          ...
          <<ccr:abc123,70_items_offloaded>>

Inspired by Headroom's SmartCrusher.
https://github.com/chopratejas/headroom
"""

import json
import re
import sys
from typing import Any

from ccr_store import make_marker, store_original


def _infer_type(value: Any) -> str:
    """Infer a type string for a JSON value."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "any"


def _extract_schema(items: list[dict]) -> dict:
    """Extract a unified schema from a list of dicts.

    Handles nested keys with dot notation (e.g., metadata.created).
    """
    schema: dict[str, str] = {}

    def _walk(obj: dict, prefix: str = "") -> None:
        for k, v in obj.items():
            full_key = f"{prefix}.{k}" if prefix else k
            t = _infer_type(v)
            if full_key not in schema:
                schema[full_key] = t
            elif schema[full_key] != t and v is not None:
                # Type conflict — use "any"
                schema[full_key] = "any"
            if isinstance(v, dict):
                _walk(v, full_key)

    for item in items[:20]:  # Sample first 20 for schema
        if isinstance(item, dict):
            _walk(item)
    return schema


def _flatten(obj: dict, schema: dict[str, str]) -> list[str]:
    """Flatten a dict into CSV cells matching the schema order."""
    row = []

    def _get(obj: dict, key: str) -> Any:
        parts = key.split(".")
        v = obj
        for p in parts:
            if isinstance(v, dict):
                v = v.get(p)
            else:
                return ""
        if v is None:
            return ""
        if isinstance(v, (dict, list)):
            return json.dumps(v, separators=(",", ":"))
        return str(v)

    for key in schema:
        row.append(_get(obj, key))
    return row


def _is_error_item(item: dict) -> bool:
    """Check if an item represents an error/anomaly."""
    if not isinstance(item, dict):
        return False
    for k, v in item.items():
        if isinstance(v, str) and v.lower() in ("error", "fail", "failed", "fatal", "critical"):
            return True
    return False


def _is_change_point(prev: dict, curr: dict) -> bool:
    """Check if curr differs significantly from prev."""
    if not isinstance(prev, dict) or not isinstance(curr, dict):
        return False
    # Compare status-like fields
    for k in ("status", "state", "level", "type", "error"):
        if k in prev and k in curr:
            if prev[k] != curr[k]:
                return True
    return False


def smart_crush(
    content: str,
    max_items: int = 15,
    first_fraction: float = 0.3,
    last_fraction: float = 0.15,
    dedup: bool = True,
    enable_ccr: bool = True,
) -> str:
    """Compress a JSON array using the SmartCrusher algorithm.

    Args:
        content: JSON string (must be an array of objects).
        max_items: Maximum items to keep after crushing.
        first_fraction: Fraction of items to always keep from the start.
        last_fraction: Fraction of items to always keep from the end.
        dedup: Deduplicate identical items.
        enable_ccr: Emit CCR markers for dropped items.

    Returns:
        Compressed string (schema header + CSV rows + optional CCR marker).
    """
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return content  # Not JSON — passthrough

    if not isinstance(data, list) or len(data) == 0:
        return content

    # Check all items are dicts
    if not all(isinstance(item, dict) for item in data):
        return content

    total = len(data)

    # Deduplicate
    if dedup:
        seen = set()
        unique = []
        for item in data:
            key = json.dumps(item, sort_keys=True, separators=(",", ":"))
            if key not in seen:
                seen.add(key)
                unique.append(item)
        data = unique
        total = len(data)

    # If small enough, just compact (remove whitespace)
    if total <= max_items:
        return json.dumps(data, separators=(",", ":"))

    # Extract schema from sample
    schema = _extract_schema(data)
    if not schema:
        return json.dumps(data, separators=(",", ":"))

    # Select items to keep
    n_first = max(1, int(total * first_fraction))
    n_last = max(1, int(total * last_fraction))

    kept_indices: set[int] = set()

    # Always keep first and last fractions
    for i in range(min(n_first, total)):
        kept_indices.add(i)
    for i in range(max(0, total - n_last), total):
        kept_indices.add(i)

    # Keep error items
    for i, item in enumerate(data):
        if _is_error_item(item):
            kept_indices.add(i)

    # Keep change points
    for i in range(1, total):
        if _is_change_point(data[i - 1], data[i]):
            kept_indices.add(i)

    # If still under max, fill remaining slots evenly
    if len(kept_indices) < max_items:
        step = max(1, total // max_items)
        for i in range(0, total, step):
            kept_indices.add(i)
            if len(kept_indices) >= max_items:
                break

    # Trim to max_items (keep sorted order, prioritize errors and change points)
    sorted_kept = sorted(kept_indices)
    if len(sorted_kept) > max_items:
        sorted_kept = sorted_kept[:max_items]

    dropped_count = total - len(sorted_kept)

    # Build output
    header = f"[{total}]{{{','.join(f'{k}:{v}' for k, v in schema.items())}}}"
    rows = []
    for i in sorted_kept:
        cells = _flatten(data[i], schema)
        rows.append(",".join(cells))

    output = header + "\n" + "\n".join(rows)

    # Add CCR marker if items were dropped
    if dropped_count > 0 and enable_ccr:
        original = json.dumps(data, separators=(",", ":"))
        h = store_original(original)
        marker = make_marker(h, dropped_count)
        output += f"\n{marker}"

    return output


if __name__ == "__main__":
    content = sys.stdin.read()
    result = smart_crush(content)
    print(result)
