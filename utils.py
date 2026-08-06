import json
import re
import ast
import hashlib
from typing import Any, Dict, List, Optional


def try_parse_json(text: str) -> Optional[Dict[str, Any]]:
    """Attempt to find and parse a JSON object inside text.

    Returns a dict if parsing succeeds, otherwise None.
    Tries the following strategies in order:
    - Find a ```json { ... } ``` block
    - Find the first {...} block in the text
    - json.loads directly
    - Fix common trailing commas and try json.loads again
    - ast.literal_eval fallback to support Python-style dict literals
    """
    # look for ```json { ... } ``` blocks first
    m = re.search(r"```json\s*(\{[\s\S]*?\})\s*```", text)
    if not m:
        m = re.search(r"(\{[\s\S]*\})", text)
    if not m:
        return None
    candidate = m.group(1)
    try:
        return json.loads(candidate)
    except Exception:
        try:
            candidate_fixed = re.sub(r",\s*}\s*", "}", candidate)
            candidate_fixed = re.sub(r",\s*\]\s*", "]", candidate_fixed)
            return json.loads(candidate_fixed)
        except Exception:
            try:
                return ast.literal_eval(candidate)
            except Exception:
                return None


def normalize_values(values: List[Any]) -> List[float]:
    """Coerce a list of values to floats. Non-numeric or missing values become 0.0."""
    normalized: List[float] = []
    for v in values:
        if v is None:
            normalized.append(0.0)
            continue
        if isinstance(v, (int, float)):
            normalized.append(float(v))
            continue
        if isinstance(v, str):
            s = v.strip().replace(",", "")
            try:
                if s == "":
                    normalized.append(0.0)
                else:
                    normalized.append(float(s))
                continue
            except Exception:
                normalized.append(0.0)
                continue
        try:
            normalized.append(float(v))
        except Exception:
            normalized.append(0.0)
    return normalized


def hash_bytes(b: bytes) -> str:
    """Return SHA1 hex digest of bytes."""
    return hashlib.sha1(b).hexdigest()
