"""Compare two bounded JSON arrays by stable string identifiers.

Hashes use SHA-256 over raw input bytes or the explicitly documented Python
JSON serialization, not a digital signature or universal canonical JSON.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
from typing import Any


class CompareError(ValueError):
    """Invalid, ambiguous or excessive input."""


@dataclass(frozen=True)
class Limits:
    max_bytes: int = 8 * 1024 * 1024
    max_records: int = 50_000
    max_depth: int = 32
    max_nodes: int = 400_000
    max_changes: int = 50_000

    def __post_init__(self) -> None:
        for field in ("max_bytes", "max_records", "max_depth", "max_nodes", "max_changes"):
            value = getattr(self, field)
            if type(value) is not int or value < 1:
                raise CompareError(f"{field} must be a positive integer")
        if self.max_depth > 128:
            raise CompareError("max_depth must not exceed 128")


def _digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def _encode(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("ascii")


def _hash(value: Any) -> str:
    return _digest(_encode(value))


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    d: dict[str, Any] = {}
    for key, value in pairs:
        if key in d:
            raise CompareError("duplicate JSON object key")
        d[key] = value
    return d


def _reject_constant(_: str) -> None:
    raise CompareError("non-finite JSON number")


def _snapshot(raw: bytes, id_field: str, limits: Limits) -> dict[str, dict]:
    if not isinstance(raw, bytes):
        raise CompareError("snapshot input must be bytes")
    if len(raw) > limits.max_bytes:
        raise CompareError("snapshot byte limit exceeded")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
                          parse_constant=_reject_constant)
    except CompareError:
        raise
    except (UnicodeError, ValueError, RecursionError, OverflowError) as exc:
        raise CompareError("invalid UTF-8 JSON snapshot") from exc
    if not isinstance(data, list):
        raise CompareError("snapshot must be a JSON array")
    if len(data) > limits.max_records:
        raise CompareError("snapshot record limit exceeded")
    # Validate values, including exponent overflow, and bound nested work.
    stack = [(data, 0)]
    seen = 0
    while stack:
        value, depth = stack.pop()
        seen += 1
        if seen > limits.max_nodes or depth > limits.max_depth:
            raise CompareError("snapshot node or depth limit exceeded")
        if isinstance(value, float) and not math.isfinite(value):
            raise CompareError("non-finite JSON number")
        if isinstance(value, dict):
            stack.extend((v, depth + 1) for v in value.values())
        elif isinstance(value, list):
            stack.extend((v, depth + 1) for v in value)
    result: dict[str, dict] = {}
    for record in data:
        if not isinstance(record, dict):
            raise CompareError("record must be an object")
        key = record.get(id_field)
        if not isinstance(key, str) or not key:
            raise CompareError("record ID must be a nonempty string")
        if key in result:
            raise CompareError("duplicate record ID")
        result[key] = record
    return result


def _pointer(parent: str, key: str) -> str:
    return parent + "/" + key.replace("~", "~0").replace("/", "~1")


def _differences(old: dict, new: dict, limit: int) -> list[dict]:
    changes: list[dict] = []
    # Objects are traversed field-by-field; arrays are atomic and ordered.
    # Canonical serialized bytes distinguish true/1 and integer/float.
    stack = [("", old, new, "compare")]
    while stack:
        path, before, after, operation = stack.pop()
        if operation == "compare":
            if isinstance(before, dict) and isinstance(after, dict):
                for key in sorted(before.keys() | after.keys(), reverse=True):
                    child = _pointer(path, key)
                    if key not in before:
                        stack.append((child, None, after[key], "added"))
                    elif key not in after:
                        stack.append((child, before[key], None, "removed"))
                    else:
                        stack.append((child, before[key], after[key], "compare"))
                continue
            if _encode(before) == _encode(after):
                continue
            operation = "changed"
        if len(changes) >= limit:
            raise CompareError("change limit exceeded; no partial report produced")
        changes.append({"path": path, "operation": operation,
                        "before_sha256": None if operation == "added" else _hash(before),
                        "after_sha256": None if operation == "removed" else _hash(after)})
    return changes


def compare_bytes(before: bytes, after: bytes, *, id_field: str = "id",
                  limits: Limits | None = None) -> dict:
    """Compare JSON snapshots without emitting ID or field values.

    Property names (JSON Pointer paths) remain visible and may be sensitive.
    Hashes are for reproducibility, not protection against guessing.
    Output order is deterministic by record ID and object property.
    """
    limits = limits or Limits()
    if not isinstance(id_field, str) or not id_field:
        raise CompareError("id_field must be a nonempty string")
    left, right = _snapshot(before, id_field, limits), _snapshot(after, id_field, limits)
    counts = dict(added=0, removed=0, changed=0, unchanged=0)
    records = []
    used_budget = 0
    for key in sorted(left.keys() | right.keys()):
        old, new = left.get(key), right.get(key)
        if old is None:
            op, fields = "added", []
        elif new is None:
            op, fields = "removed", []
        else:
            fields = _differences(old, new, limits.max_changes - used_budget)
            op = "changed" if fields else "unchanged"
        counts[op] += 1
        if op != "unchanged":
            used_budget += max(1, len(fields))
            if used_budget > limits.max_changes:
                raise CompareError("change limit exceeded; no partial report produced")
            records.append({"id_sha256": _hash(key), "operation": op,
                            "before_sha256": _hash(old) if old is not None else None,
                            "after_sha256": _hash(new) if new is not None else None,
                            "fields": fields})
    return {
        "schema_version": 1,
        "id_field": id_field,
        "before": {"sha256": _digest(before), "records": len(left)},
        "after": {"sha256": _digest(after), "records": len(right)},
        "counts": counts,
        "records": records,
    }


def compare_files(before: str | Path, after: str | Path, *,
                  id_field: str = "id", limits: Limits | None = None) -> dict:
    """Read two explicitly selected local files, without modifying either."""
    limits = limits or Limits()
    def read(path: str | Path) -> bytes:
        try:
            with Path(path).open("rb") as f:
                raw = f.read(limits.max_bytes + 1)
        except (OSError, ValueError) as exc:
            raise CompareError("could not read snapshot") from exc
        if len(raw) > limits.max_bytes:
            raise CompareError("snapshot byte limit exceeded")
        return raw
    return compare_bytes(read(before), read(after), id_field=id_field, limits=limits)
