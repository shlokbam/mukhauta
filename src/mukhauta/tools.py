"""Which tool may see which private data, and how to read tool data."""
import json
import re

from .types import TYPES, PolicyError

_PERSON_WORDS = set(
    "full first middle last sur legal customer user holder account applicant borrower coapplicant father fathers mother "
    "mothers husband wife spouse nominee patient employee student teacher owner contact person guest member payee payer "
    "beneficiary sender receiver recipient tenant landlord card".split()
)


class ToolError(Exception):
    """A tool failed. The message is masked, so it can be shown to the AI."""


class ToolRules:
    """{"tool": ["PAN"]} for all arguments, {"tool": {"pan": ["PAN"]}} for one."""

    def __init__(self, rules, find=TYPES):
        if not isinstance(rules, dict):
            raise PolicyError("tools must be a dictionary of tool names and rules")
        self._rules = {}
        for tool, rule in rules.items():
            by_argument = rule if isinstance(rule, dict) else {None: rule}
            for allowed in by_argument.values():
                if not isinstance(allowed, (list, tuple, set, frozenset)) or not find.issuperset(allowed):
                    raise PolicyError(f"the rule for {tool} is {allowed!r}, but it must list types that this policy "
                                      f"finds: {', '.join(sorted(find))}")
            self._rules[tool] = {argument: frozenset(allowed) for argument, allowed in by_argument.items()}

    def allowed(self, tool, argument):
        """Types this tool may see in this argument. Nothing, unless a rule says so."""
        rule = self._rules.get(tool, {})
        return rule.get(None, frozenset()) | rule.get(argument, frozenset())

    def shown_name(self, tool):
        # The AI chooses the name, so an unknown one could hide private data.
        return tool if tool in self._rules else "a tool without a rule"


def walk(data, change, key=""):
    """Copy JSON-like data, passing every key and value through change(value, key)."""
    if data is None or isinstance(data, bool):
        return data
    if isinstance(data, (str, int, float)):
        return change(data, key)
    if isinstance(data, dict):
        return {walk(k, change): walk(v, change, str(k)) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [walk(item, change, key) for item in data]
    raise TypeError(f"cannot check {type(data).__name__} data")


def from_json(text):
    """The object or list inside JSON text, or None when it is ordinary text."""
    if text.lstrip()[:1] in ("{", "["):
        try:
            return json.loads(text)
        except ValueError:
            pass
    return None


def to_json(data):
    return json.dumps(data, ensure_ascii=False)


def long_number(value):
    """Numbers long enough to be an ID, as text. None for all others."""
    if isinstance(value, float):
        if not value.is_integer():
            return None
        value = int(value)
    return str(value) if abs(value) >= 10**8 else None


def hint(key):
    """ "aadhaarNumber" becomes "aadhaar number: ", which the finders understand."""
    words = _key_words(key)
    return " ".join(words) + ": " if words else ""


def is_person_name(key):
    words = _key_words(key)
    if words in (["surname"], ["naam"], ["नाम"]):
        return True
    return words[-1:] == ["name"] and _PERSON_WORDS.issuperset(words[:-1])


def _key_words(key):
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", key[:60])
    return re.sub(r"[_\-.\s']+", " ", spaced).lower().split()
