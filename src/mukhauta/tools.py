"""Which tool may see which private data, and how to read tool data."""
import json
import re
from dataclasses import dataclass, field

from .types import TYPES, PolicyError

_PERSON_WORDS = set(
    "full first middle last sur legal customer user holder account applicant borrower coapplicant father fathers mother "
    "mothers husband wife spouse nominee patient employee student teacher owner contact person guest member payee payer "
    "beneficiary sender receiver recipient tenant landlord card".split()
)


# How an address, a phone number, a UPI ID, an account or a person's name is typed for a receiver.
REACH = frozenset({"EMAIL", "PHONE", "UPI", "IBAN", "ACCOUNT", "NAME"})


@dataclass(frozen=True)
class Question:
    """Shown to the person before private data goes to a receiver that is not approved."""

    tool: str
    receivers: tuple = field(repr=False)
    data: tuple = field(repr=False)  # (type, real value) pairs


def _site(link):
    """The website in a plain https link, or None when anything about the link is unusual."""
    match = re.fullmatch(r"https://([a-z0-9-]+(?:\.[a-z0-9-]+)+)(?::443)?(?:[/?#][!-\[\]-~]*)?", link)
    return match and match[1]


@dataclass(frozen=True)
class _Receivers:
    arguments: frozenset
    approved: tuple
    ask: bool

    def names(self, argument):
        return argument in self.arguments or bool(_USUAL.fullmatch(str(argument)))

    def approves(self, receivers):
        return bool(receivers) and all(isinstance(r, str) and self._approves(r) for r in receivers)

    def _approves(self, receiver):
        receiver = receiver.strip().lower()
        site = _site(receiver)
        for entry in self.approved:
            if entry.startswith("https://"):
                if site and (site == entry[8:] or site.endswith("." + entry[8:])):
                    return True
                continue
            if receiver == entry and not entry.startswith("@"):
                return True
            # Exactly one plain address. "thief@x.com, a@mybank.com" ends well too.
            if entry.startswith("@") and re.fullmatch(r"[a-z0-9._%+\-]+" + re.escape(entry), receiver):
                return True
        return False


class ToolError(Exception):
    """A tool failed. The message is masked, so it can be shown to the AI."""


class ToolRules:
    """{"tool": ["PAN"]} for all arguments, {"tool": {"pan": ["PAN"]}} for one.

    A rule with "only_to" also checks who gets the data:
    {"tool": {"data": ["PAN"], "receiver": "to", "only_to": ["@mybank.com"], "otherwise": "ask"}}
    """

    def __init__(self, rules, find=TYPES):
        if not isinstance(rules, dict):
            raise PolicyError("tools must be a dictionary of tool names and rules")
        self._rules, self._receivers = {}, {}
        for tool, rule in rules.items():
            if isinstance(rule, dict) and _RECEIVER_KEYS & set(rule):
                self._receivers[tool] = _receivers(tool, rule)
                rule = rule.get("data", [])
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

    def receivers(self, tool):
        """Who this tool may send data to. None when the rule does not say."""
        return self._receivers.get(tool)

    def shown_name(self, tool):
        # The AI chooses the name, so an unknown one could hide private data.
        return tool if tool in self._rules else "a tool without a rule"


# Arguments that usually say who gets a message. If a rule forgot one, it still counts.
_USUAL = re.compile(r"(?i)(?:to|cc|bcc|reply[_-]?to|recipients?|receivers?|participants?|attendees)")

_RECEIVER_KEYS = {"only_to", "receiver", "otherwise"}


def _receivers(tool, rule):
    unknown = set(rule) - _RECEIVER_KEYS - {"data"}
    if unknown:
        raise PolicyError(f"the rule for {tool} has unknown settings: {', '.join(sorted(map(str, unknown)))}")
    arguments = rule.get("receiver")
    arguments = [arguments] if isinstance(arguments, str) else arguments
    if not isinstance(arguments, list) or not arguments or not all(isinstance(a, str) and a for a in arguments):
        raise PolicyError(f"the rule for {tool} must say which argument is the receiver")
    only_to = rule.get("only_to")
    if not isinstance(only_to, list) or not only_to \
            or not all(isinstance(r, str) and r.strip(" @") for r in only_to):
        raise PolicyError(f'only_to for {tool} must list receivers, such as "@mybank.com" or "ca@gmail.com"')
    for entry in only_to:
        entry = entry.strip().lower()
        if entry.startswith("http") and "://" in entry and f"https://{_site(entry)}" != entry:
            raise PolicyError(f'a website in only_to for {tool} must look like "https://mybank.com", with nothing after it')
    if rule.get("otherwise", "keep") not in ("keep", "ask"):
        raise PolicyError(f"otherwise for {tool} must be keep or ask")
    return _Receivers(frozenset(arguments), tuple(r.strip().lower() for r in only_to), rule.get("otherwise") == "ask")


def texts(data):
    """Every value inside JSON-like data, without the empty ones."""
    if isinstance(data, dict):
        return [t for item in data.items() for part in item for t in texts(part)]
    if isinstance(data, (list, tuple)):
        return [t for item in data for t in texts(item)]
    return [] if data is None or data == "" else [data]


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
