from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

TYPES = frozenset({"AADHAAR", "PAN", "PHONE", "UPI", "EMAIL", "NAME", "CARD", "IBAN", "NATIONAL_ID", "PASSPORT", "ACCOUNT",
                   "SECRET"})


class PolicyError(ValueError):
    """The rules have a mistake, so the guard does not start."""


@dataclass(frozen=True)
class Finding:
    """One piece of private data: where it is, never what it says."""

    type: str
    start: int
    end: int
    score: float
    why: str = "looks like a name"


@dataclass(frozen=True)
class MaskResult:
    text: str
    findings: tuple[Finding, ...]


def _clock():
    return datetime.now(timezone.utc)


def now():
    return _clock().isoformat(timespec="seconds")


def days_ago(days):
    """Anything stored before this time is older than the limit. None: no limit."""
    return None if days is None else (_clock() - timedelta(days=days)).isoformat(timespec="seconds")
