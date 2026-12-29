"""Pure-Python text normalization helpers (diacritic folding and Spanish uppercase)."""

import unicodedata


def fold_diacritics(text: str) -> str:
    """Remove combining diacritics, collapse whitespace, and lowercase for accent-free search."""
    decomposed = unicodedata.normalize("NFD", text)
    without_marks = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(without_marks.lower().split())


def matches_diacritic_insensitive(query: str, *fields: str | None) -> bool:
    """Return True if all whitespace-separated query tokens match across the given fields."""
    folded_query = fold_diacritics(query)
    if not folded_query:
        return True
    haystack = fold_diacritics(" ".join(field for field in fields if field))
    return all(token in haystack for token in folded_query.split())


def normalize_upper(text: str) -> str:
    """Strip surrounding whitespace and uppercase text while preserving Spanish characters."""
    return text.strip().upper()
