"""Swap private data for labels before the AI, and back again for the user."""
import re

from .clean import clean
from .finders import find_ids, merge
from .names import PresidioNames, find_introduced_names
from .store import MemoryStore
from .types import Finding, MaskResult

# Also accepts the small changes a model makes when it repeats a label.
_LABEL = re.compile(r"(?:<|&lt;)\s*([A-Z]+_\d+)\s*(?:>|&gt;)", re.I)


class MaskError(Exception):
    """Masking failed, so the text must not be sent to the AI."""


class Guard:
    def __init__(self, name_finder=None):
        self._find_names = name_finder or PresidioNames()
        self._store = MemoryStore()

    def mask(self, text, *, user, chat):
        _check(text, user, chat)
        findings = None
        try:
            findings = self._find(text)
        except Exception:
            pass
        # Raised outside the except block: the original error may quote the text.
        if findings is None:
            raise MaskError("could not check the text for private data, so it was not masked")

        parts, copied = [], 0
        for f in findings:
            value = text[f.start:f.end]
            label = self._store.label_for(user, chat, f.type, _normal(f.type, value), value)
            parts += [text[copied:f.start], f"<{label}>"]
            copied = f.end
        return MaskResult("".join(parts) + text[copied:], tuple(findings))

    def unmask(self, text, *, user, chat):
        _check(text, user, chat)

        def real(match):
            value = self._store.value_of(user, chat, match[1].upper())
            return match[0] if value is None else value

        return _LABEL.sub(real, text)

    def _find(self, text):
        # A label typed by the user is masked like any other value, so it can
        # never be swapped for real data on the way back.
        typed = [Finding("TEXT", *m.span(), 1.0) for m in _LABEL.finditer(text)]
        return merge([*typed, *find_ids(text), *find_introduced_names(text), *self._find_names(text)])


def _check(text, user, chat):
    if not isinstance(text, str):
        raise TypeError(f"text must be a string, not {type(text).__name__}")
    for name, value in (("user", user), ("chat", chat)):
        if not isinstance(value, str) or not value:
            raise ValueError(f"{name} must be a non-empty string")


def _normal(kind, value):
    """One form for the same value written in different ways."""
    if kind == "TEXT":
        return value
    value = clean(value).text
    if kind == "AADHAAR":
        return re.sub(r"\D", "", value)
    if kind == "PHONE":
        return re.sub(r"\D", "", value)[-10:]
    if kind == "PAN":
        return re.sub(r"[ -]", "", value).upper()
    return " ".join(value.casefold().split())
