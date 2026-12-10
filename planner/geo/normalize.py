"""Place-name normalization shared by the Gazetteer builder and runtime lookups."""

import re

# Census "legal/statistical area description" suffixes, longest first.
_LSAD_SUFFIXES = (
    "CITY AND BOROUGH",
    "MUNICIPALITY",
    "TOWNSHIP",
    "BOROUGH",
    "VILLAGE",
    "CITY",
    "TOWN",
    "CDP",
)
_TOKEN_MAP = {"ST": "SAINT", "STE": "SAINTE", "FT": "FORT", "MT": "MOUNT", "PT": "POINT"}
_WS = re.compile(r"\s+")
_PAREN = re.compile(r"\s*\(.*?\)")
_CONSOLIDATED = re.compile(r"\s+(UNIFIED|METROPOLITAN|CONSOLIDATED) GOVERNMENT$")


def normalize_place_name(name: str, strip_lsad: bool = False) -> str:
    """Canonical key for a US place name, e.g. ``"St. Louis city"`` -> ``"SAINT LOUIS"``.

    ``strip_lsad`` removes a trailing Census area-type word; use it only for Gazetteer
    names, never for user/CSV input (``"Carson City"`` must stay intact).
    """
    text = _WS.sub(" ", name.upper().strip())
    if strip_lsad:
        text = _PAREN.sub("", text).strip()  # "Indianapolis city (balance)"
        text, n_consolidated = _CONSOLIDATED.subn("", text)  # "... metropolitan government"
        text = text.strip()
        if "-" in text and (n_consolidated or " COUNTY" in text):
            text = text.split("-")[0]
        for suffix in _LSAD_SUFFIXES:
            if text.endswith(" " + suffix):
                text = text[: -len(suffix) - 1]
                break
    text = text.replace(".", "").replace("'", "").replace("-", " ")
    tokens = [_TOKEN_MAP.get(tok, tok) for tok in text.split()]
    return " ".join(tokens)


def gazetteer_keys(name: str) -> list[str]:
    """Lookup keys for one Gazetteer name: LSAD-stripped first, then the full name.

    The full name keeps places such as "Carson City" or "Boise City" reachable.
    """
    stripped = normalize_place_name(name, strip_lsad=True)
    keys = [stripped, normalize_place_name(name)]
    if stripped.endswith(" CITY"):  # "Boise City city" -> also "BOISE"
        keys.append(stripped[: -len(" CITY")])
    return [k for i, k in enumerate(keys) if k and k not in keys[:i]]
