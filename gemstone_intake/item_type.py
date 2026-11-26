"""Single stone (SS) vs parcel packet (PP).

Rule (per user, 2026-11-25): a certificate covering exactly one stone is SS;
more than one stone sent under the certification is a parcel packet, PP.

The piece count can come from two places; both are supported:
  1. `pcs_excel`  - a Pcs column in the manager's intake Excel
  2. `pcs_cert`   - a stone count read off the certificate image by the vision step

Precedence: explicit Type override (SS/PP) > Excel Pcs > certificate count.
If both counts are present and disagree, the row is flagged for review
(status "review") rather than silently trusting one of them.
If neither is known the row defaults to SS and says so in `note`.
"""
from dataclasses import dataclass
from typing import Optional


@dataclass
class ItemTypeResult:
    type: str = "SS"
    status: str = "ok"      # "ok" | "review"
    note: str = ""
    pieces: Optional[int] = None
    source: str = ""        # "override" | "excel" | "certificate" | "default"


def _check(n: Optional[int], label: str) -> Optional[int]:
    if n is None:
        return None
    if int(n) < 1:
        raise ValueError(f"{label} must be >= 1, got {n}")
    return int(n)


def item_type(pcs_excel: Optional[int] = None, pcs_cert: Optional[int] = None,
              override: str = "") -> ItemTypeResult:
    o = (override or "").strip().upper()
    if o:
        if o not in ("SS", "PP"):
            raise ValueError(f"Type must be SS or PP, got {override!r}")
        return ItemTypeResult(type=o, source="override")

    ex, ce = _check(pcs_excel, "Pcs"), _check(pcs_cert, "certificate stone count")

    if ex is not None and ce is not None and ex != ce:
        return ItemTypeResult(
            type="PP" if max(ex, ce) > 1 else "SS", status="review", pieces=ex,
            source="excel",
            note=f"Pcs in Excel ({ex}) differs from certificate stone count ({ce})")
    if ex is not None:
        return ItemTypeResult(type="SS" if ex == 1 else "PP", pieces=ex, source="excel")
    if ce is not None:
        return ItemTypeResult(type="SS" if ce == 1 else "PP", pieces=ce, source="certificate")
    return ItemTypeResult(type="SS", source="default",
                          note="piece count unknown - assumed single stone")
