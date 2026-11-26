"""Sequential stock-ID generation for SINGLE stones.

The manager supplies the last stock ID already in the ERP (e.g. "T001448").
New IDs continue from it, keeping the prefix and the zero-padded width, so
they look exactly like IDs the ERP itself issues.  Parcel packets (PP) do NOT
use this: they keep the existing BULK PP Item# logic.

Why sequential and not random: a random ID can collide with an existing
stone and break the import; continuing from the last ID cannot, as long as the
seed is fresh.  Pass `taken` (IDs from an ERP stock export) to skip anything
already used, as a safety net against a stale seed.
"""
import re
from typing import Iterable, List, Optional, Set, Tuple

_ID_RE = re.compile(r"(.*?)(\d+)")


def parse_last_id(last_id: str) -> Tuple[str, int, int]:
    """'T001448' -> ('T', 1448, 6).  Raises ValueError if there are no digits."""
    s = (last_id or "").strip()
    m = _ID_RE.fullmatch(s)
    if not m:
        raise ValueError(
            f"Last stock ID {last_id!r} must end in digits, e.g. T001448"
        )
    prefix, digits = m.group(1), m.group(2)
    return prefix, int(digits), len(digits)


def generate_ids(last_id: str, count: int,
                 taken: Optional[Iterable[str]] = None) -> List[str]:
    """Return `count` new IDs after `last_id`, skipping any in `taken`."""
    if count < 0:
        raise ValueError("count must be >= 0")
    prefix, num, width = parse_last_id(last_id)
    used: Set[str] = {t.strip().upper() for t in (taken or [])}
    out: List[str] = []
    while len(out) < count:
        num += 1
        cand = f"{prefix}{num:0{width}d}"  # width grows naturally past 999999
        if cand.upper() in used:
            continue
        out.append(cand)
    return out
