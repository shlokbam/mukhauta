"""Swap private data for labels before the AI, and back again for the user."""
import re

from .clean import clean
from .finders import find_ids, merge
from .names import AllNames, find_introduced_names
from .store import MemoryStore
from .types import Finding, MaskResult

# Also accepts the small changes a model makes when it repeats a label.
_LABEL = re.compile(r"(?:<|&lt;)\s*([A-Z]+_\d+)\s*(?:>|&gt;)", re.I)


class MaskError(Exception):
    """Masking failed, so the text must not be sent to the AI."""


class Guard:
    def __init__(self, name_finder=None, store=None):
        self._find_names = name_finder or AllNames()
        self._store = store or MemoryStore()

    def mask(self, text, *, user, chat):
        _check(text, user, chat)
        labels = None
        try:
            findings = self._find(text)
            values = [text[f.start:f.end] for f in findings]
            labels = self._store.labels_for(
                user, chat, [(f.type, _normal(f.type, value), value) for f, value in zip(findings, values)])
            self._store.record(user, "masked", [(label, f.type, f.why) for f, label in zip(findings, labels)])
        except Exception:
            pass
        # Raised outside the except block: the original error may quote the text.
        if labels is None:
            raise MaskError("could not check the text for private data, so it was not masked")

        parts, copied = [], 0
        for f, label in zip(findings, labels):
            parts += [text[copied:f.start], f"<{label}>"]
            copied = f.end
        return MaskResult("".join(parts) + text[copied:], tuple(findings))

    def unmask(self, text, *, user, chat):
        _check(text, user, chat)
        labels = [m[1].upper() for m in _LABEL.finditer(text)]
        if not labels:
            return text
        values = self._store.values_of(user, chat, labels)
        self._store.record(user, "unmasked", [(x, x.rpartition("_")[0], "shown to the user") for x in values])
        return _LABEL.sub(lambda m: values.get(m[1].upper(), m[0]), text)

    def my_data(self, user):
        """Everything stored about this user. Show it only to them."""
        return self._store.my_data(user)

    def history(self, user):
        """What was masked, when and why. Contains no real values."""
        return self._store.history(user)

    def delete(self, user):
        """Forget this user everywhere the store can reach. Returns a receipt."""
        return self._store.delete(user)

    def _find(self, text):
        # A label typed by the user is masked like any other value, so it can
        # never be swapped for real data on the way back.
        typed = [Finding("TEXT", *m.span(), 1.0, "looks like one of our labels") for m in _LABEL.finditer(text)]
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
