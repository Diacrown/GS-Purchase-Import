"""Map an AGL colour description onto EZ JEMS's three colour fields.

EZ JEMS has separate Colour, Overtone and Intensity masters, so
"Vivid Blue (Cornflower Blue)" becomes
    colour="Blue", intensity="Vivid", overtone="",
    remarks="Vivid Blue (Cornflower Blue)"   (full AGL wording, always kept)

Anything that can't be mapped cleanly is returned with status="review" so the
row goes to the manual-check file instead of being guessed.
"""
import csv
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DATA = Path(__file__).parent / "data"


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))  # Roséish -> Roseish
    return re.sub(r"\s+", " ", s.replace("-", " ")).strip().lower()


def _load(name: str, col: str = "value", scope: Optional[str] = None) -> Dict[str, str]:
    out: Dict[str, str] = {}
    with open(DATA / name, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            v = r[col].strip()
            if v and (scope is None or r.get("scope") == scope):
                out[_norm(v)] = v
    return out


COLOURS = _load("colour.csv", scope="gem")
OVERTONES = _load("overtone.csv")
# Single-token overtone spellings AGL may use
OVERTONE_ALIASES = {"purpleish": "purplish", "roseish": "roseish"}
INTENSITIES = {k: v for k, v in _load("intensity.csv").items()
               if k.isalpha() or " " in k}  # drop "+", "-", digits: too ambiguous in free text
_INTENSITY_PHRASES = sorted(INTENSITIES, key=lambda p: -len(p.split()))


@dataclass
class ColourResult:
    colour: str = ""
    overtone: str = ""
    intensity: str = ""
    remarks: str = ""
    status: str = "ok"          # "ok" | "review" | "missing"
    reason: str = ""


def _take_intensity(tokens: List[str]) -> Tuple[str, List[str]]:
    for phrase in _INTENSITY_PHRASES:
        p = phrase.split()
        for i in range(len(tokens) - len(p) + 1):
            if tokens[i:i + len(p)] == p:
                return INTENSITIES[phrase], tokens[:i] + tokens[i + len(p):]
    return "", tokens


def parse_colour(text: str) -> ColourResult:
    raw = (text or "").strip()
    if not raw:
        return ColourResult(status="missing", reason="no colour on the report")

    res = ColourResult(remarks=raw)
    paren = " ".join(re.findall(r"\(([^)]*)\)", raw))
    main = _norm(re.sub(r"\([^)]*\)", " ", raw))

    # 1. the whole thing is already a master colour ("Blue", "Mix Color")
    if main in COLOURS:
        res.colour = COLOURS[main]
        if paren:                            # e.g. "Blue (Cornflower)"
            res.intensity, _ = _take_intensity(_norm(paren).split())
        return res

    tokens = main.split()
    res.intensity, tokens = _take_intensity(tokens)
    if not res.intensity and paren:          # e.g. "Blue (Cornflower)"
        res.intensity, _ = _take_intensity(_norm(paren).split())

    rest: List[str] = []
    for t in tokens:
        t = OVERTONE_ALIASES.get(t, t)
        if t in OVERTONES and not res.overtone:
            res.overtone = OVERTONES[t]
        else:
            rest.append(t)

    cand = " ".join(rest)
    if cand in COLOURS:
        res.colour = COLOURS[cand]
    else:
        res.status = "review"
        res.reason = (f"could not match colour {cand or '(nothing left)'!r} "
                      f"from {raw!r} to the ERP colour list")
    return res
