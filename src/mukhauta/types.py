from dataclasses import dataclass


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
