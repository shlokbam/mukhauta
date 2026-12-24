"""Swap private data for labels before the AI, and back again for the user."""
import json
import re
from dataclasses import replace

from .clean import clean
from .finders import find_ids, merge
from .names import AllNames, find_introduced_names
from .policy import load_policy
from .store import MemoryStore
from .tools import REACH, Question, ToolError, ToolRules, from_json, hint, is_person_name, long_number, texts, to_json, walk
from .types import Finding, MaskResult, days_ago

# Also accepts the small changes a model makes when it repeats a label.
_LABEL = re.compile(r"(?:<|&lt;)\s*([A-Z]+(?:_[A-Z]+)*_\d+)\s*(?:>|&gt;)", re.I)

_SURE = 0.75
_LETTER = r"[\w\u0900-\u0963]"  # Hindi vowel signs are not \w


# For the agent's system prompt. Without it, some AIs take a label for a form that nobody filled in, and stop.
LABELS_NOTE = (
    "Private details have been replaced by labels in angle brackets, such as <PAN_n>, where n is a number. Use a "
    "label as if it were the real detail: copy it exactly, also into tool calls, and never ask for the real one."
)


class MaskError(Exception):
    """Masking failed, so the text must not be sent to the AI."""


class Guard:
    def __init__(self, name_finder=None, store=None, tools=None, policy="dpdp", *, names="full", app="", ask=None):
        """names="basic" needs no language model, but finds only introduced names ("my name is ...").

        ask(question) is called when a rule says "otherwise: ask". Only True lets the data go, and only once.
        """
        if names not in ("full", "basic"):
            raise ValueError('names must be "full" or "basic"')
        self.policy = load_policy(policy)
        self.app = app  # shown in the history
        self.ask = ask
        self.seen = {}  # fingerprint of a text already checked -> the masked text
        if "NAME" not in self.policy.find:
            self._find_names = None
        else:
            self._find_names = name_finder or (AllNames() if names == "full" else lambda text: [])
        self._store, self._finder = store or MemoryStore(), name_finder or self._find_names
        self._rules = self.policy.tools if tools is None else ToolRules(tools, self.policy.find)

    @classmethod
    def local(cls, app, **options):
        """A guard that uses this computer's shared vault, which the dashboard reads."""
        from .local import open_vault

        return cls(store=open_vault(), app=app, **options)

    def with_policy(self, policy):
        """Another guard with other rules, over the same stored data and the same loaded name models."""
        return Guard(self._finder, self._store, policy=policy, app=self.app, ask=self.ask)

    def protect(self, client, *, user, chat="main"):
        """Wrap an OpenAI-style or Claude client, so everything it sends is masked."""
        from .protect import protect

        _check_ids(user, chat)
        return protect(self, client, user, chat)

    def mask(self, text, *, user, chat, from_ai=False):
        """from_ai: this is an earlier reply from the AI, so our own labels in it are kept."""
        _check(text, user, chat)
        return MaskResult(*_or_stop(lambda: self._hide(text, user, chat, from_ai=from_ai)))

    def knows_labels(self, masked, *, user, chat):
        """Are the labels in this masked text still in the store? Not after a delete."""
        labels = {m[1].upper() for m in _LABEL.finditer(masked)}
        return not labels or labels == set(self._store.values_of(user, chat, sorted(labels)))

    def _hide(self, text, user, chat, key="", from_ai=False):
        """Swap everything private in the text for labels."""
        prefix = hint(key)
        ours = [m for m in _LABEL.finditer(text)] if from_ai else []
        real = self._store.values_of(user, chat, [m[1].upper() for m in ours]) if ours else {}
        ours = [m.span() for m in ours if m[1].upper() in real]
        findings = _without_prefix(self._find(prefix + text, [(a + len(prefix), b + len(prefix)) for a, b in ours]), len(prefix))
        if text and self._find_names and is_person_name(key):
            findings.append(Finding("NAME", 0, len(text), 0.9, "field name"))
        findings = _outside(merge([*findings, *self._hidden_before(text, user, chat)]), ours, text)
        labels = self._labels(text, findings, user, chat)
        self._store.record(user, "masked", [(label, f.type, f.why) for f, label in zip(findings, labels)], app=self.app)
        return _swap(text, [(f.start, f.end, f"<{label}>") for f, label in zip(findings, labels)]), tuple(findings)

    def _hidden_before(self, text, user, chat):
        """A value hidden once in a chat stays hidden, even where the finders would miss it."""
        for kind, value in self._store.known(user, chat):
            if kind != "TEXT" and len(value) > 2 and value in text:
                for m in re.finditer(rf"(?<!{_LETTER}){re.escape(value)}(?!{_LETTER})", text):
                    yield Finding(kind, *m.span(), 0.9, "hidden earlier in this chat")

    def _labels(self, text, findings, user, chat):
        values = [text[f.start:f.end] for f in findings]
        return self._store.labels_for(
            user, chat, [(f.type, _normal(f.type, value), value) for f, value in zip(findings, values)])

    def unmask(self, text, *, user, chat):
        _check(text, user, chat)
        labels = [m[1].upper() for m in _LABEL.finditer(text)]
        if not labels:
            return text
        values = self._store.values_of(user, chat, labels)
        self._store.record(user, "unmasked", [(x, x.rpartition("_")[0], "shown to the user") for x in values], app=self.app)
        return _LABEL.sub(lambda m: values.get(m[1].upper(), m[0]), text)

    def question(self, tool, args, *, user, chat):
        """What to ask the person before this tool call, or None. For apps that can't wait inside ask()."""
        _check_ids(user, chat)

        def look():
            data = from_json(args) if isinstance(args, str) else args
            rule = self._rules.receivers(tool)
            if rule is None or not rule.ask or not isinstance(data, dict):
                return None
            return self._question(rule, tool, data, user, chat)

        return _or_stop(look)

    def receiver_approved(self, tool, args, *, user, chat):
        """Is everyone who would get this tool call on the approved list?"""
        _check_ids(user, chat)
        data = from_json(args) if isinstance(args, str) else args
        rule = self._rules.receivers(tool)
        if rule is None or not isinstance(data, dict):
            return False
        return _or_stop(lambda: rule.approves(
            [self._receiver(t, user, chat) for k, v in data.items() if rule.names(k) for t in texts(v)]))

    def tool_call(self, tool, args, *, user, chat, answer=None):
        """Call before a tool runs. Real values go only where the rules allow.

        args can be a dictionary, or JSON text as LLM APIs send it.
        answer is the person's reply to question(). Without it, ask() is called when it is needed.
        """
        _check_ids(user, chat)

        def open_all():
            data = from_json(args) if isinstance(args, str) else args
            as_text = data is not None and isinstance(args, str)
            data = args if data is None else data
            rule = self._rules.receivers(tool)
            if rule is not None:
                opened = self._open_for(rule, tool, data, user, chat, answer)
            elif isinstance(data, dict):
                opened = {k: walk(v, self._opener(tool, k, user, chat), str(k)) for k, v in data.items()}
            else:
                opened = walk(data, self._opener(tool, None, user, chat))
            return to_json(opened) if as_text else opened

        return _or_stop(open_all)

    def tool_result(self, tool, result, *, user, chat):
        """Call after a tool runs, before the AI reads the result."""
        return self.mask_data(result, user=user, chat=chat)

    def mask_data(self, data, *, user, chat, from_ai=False):
        """Mask every text in a dictionary, a list or JSON text."""
        _check_ids(user, chat)

        def change(value, key):
            text = value if isinstance(value, str) else long_number(value)
            if text is None:
                return value
            masked, findings = self._hide(text, user, chat, key, from_ai)
            return masked if findings else value

        def hide_all():
            parsed = from_json(data) if isinstance(data, str) else None
            return walk(data, change) if parsed is None else to_json(walk(parsed, change))

        return _or_stop(hide_all)

    def run(self, tool, function, args, *, user, chat):
        """Run a tool with both checks. Errors are masked too."""
        real = self.tool_call(tool, args, user=user, chat=chat)
        try:
            result, problem = function(**real), None
        except Exception as error:
            result, problem = None, f"{type(error).__name__}: {error}"
        if problem is not None:
            raise ToolError(self.mask(problem, user=user, chat=chat).text)
        return self.tool_result(tool, result, user=user, chat=chat)

    def _question(self, rule, tool, data, user, chat):
        """None when the receiver is approved or nothing private would go out."""
        asked_for = [t for k, v in data.items() if rule.names(k) for t in texts(v)]
        to = [self._receiver(t, user, chat) for t in asked_for]
        if not to or rule.approves(to):
            return None
        private = self._allowed_in(tool, {k: v for k, v in data.items() if not rule.names(k)}, user, chat)
        if len(to) > 1:
            private += tuple((_kind(label), real) for label, real in zip(asked_for, to) if label != real)
        return Question(tool, tuple(map(str, to)), private) if private else None

    def _open_for(self, rule, tool, data, user, chat, answer):
        """Open the arguments of a tool that sends data to someone, after checking who."""
        if not isinstance(data, dict):
            return walk(data, self._opener(tool, None, user, chat, frozenset(), "the receiver is not clear"))
        to = [self._receiver(t, user, chat) for k, v in data.items() if rule.names(k) for t in texts(v)]
        approved, why = rule.approves(to), "the receiver is approved"
        if not approved:
            why = "the receiver is not approved"
            question = self._question(rule, tool, data, user, chat) if rule.ask and (self.ask or answer is not None) else None
            if question:
                approved = (self.ask(question) if answer is None else answer) is True
                why = f"the person said {'yes' if approved else 'no'} to a receiver that is not approved"
        # One receiver sees only their own address. Several could see each other's.
        reachable = approved or len(to) == 1

        def address(value, key):
            return self._receiver(value, user, chat) if reachable else value

        opened = {}
        for k, v in data.items():
            if rule.names(k):
                opened[k] = walk(v, address, str(k))
            else:
                allowed = self._rules.allowed(tool, k) if approved else frozenset()
                opened[k] = walk(v, self._opener(tool, k, user, chat, allowed, why), str(k))
        return opened

    def _receiver(self, value, user, chat):
        """The real address behind a label. A label inside a longer text stays: "<PAN_1>@thief.com"."""
        label = _LABEL.fullmatch(value.strip()) if isinstance(value, str) else None
        if label is None or label[1].rpartition("_")[0].upper() not in REACH:
            return value
        return self._store.values_of(user, chat, [label[1].upper()]).get(label[1].upper(), value)

    def _allowed_in(self, tool, args, user, chat):
        """The private values that this tool would get if the receiver were approved."""
        found = {}
        for k, v in args.items():
            allowed = self._rules.allowed(tool, k)
            labels = [m[1].upper() for t in texts(v) if isinstance(t, str) for m in _LABEL.finditer(t)]
            for label, value in self._store.values_of(user, chat, labels).items():
                if label.rpartition("_")[0] in allowed:
                    found[label] = (label.rpartition("_")[0], value)
        return tuple(found.values())

    def _opener(self, tool, argument, user, chat, allowed=None, receiver=""):
        rule, name = self._rules.allowed(tool, argument), self._rules.shown_name(tool)
        allowed = rule if allowed is None else allowed

        def change(value, key):
            text = value if isinstance(value, str) else long_number(value)
            if text is None:
                return value
            typed = list(_LABEL.finditer(text))
            real = self._store.values_of(user, chat, [m[1].upper() for m in typed]) if typed else {}
            # (start, end, label, real value) for every label we made
            pieces = [(*m.span(), m[1].upper(), real[m[1].upper()]) for m in typed if m[1].upper() in real]
            # The AI may also write a raw ID that it learned somewhere else.
            prefix = hint(key)
            raw = [f for f in _without_prefix(find_ids(prefix + text, self.policy.find), len(prefix))
                   if not any(f.start < m.end() and m.start() < f.end for m in typed)]
            for f, label in zip(raw, self._labels(text, raw, user, chat) if raw else []):
                pieces.append((f.start, f.end, label, text[f.start:f.end]))
            if not pieces:
                return value

            swaps, log = [], []
            for start, end, label, real_value in sorted(pieces):
                kind = label.rpartition("_")[0]
                given = kind in allowed
                swaps.append((start, end, real_value if given else f"<{label}>"))
                why = f"{name} is {'' if kind in rule else 'not '}allowed {kind}"
                if receiver and kind in rule:
                    why = receiver if receiver.startswith("the person") else f"{why}, {'and' if given else 'but'} {receiver}"
                log.append(("given to tool" if given else "kept from tool", label, kind, why))
            for action, *entry in log:
                self._store.record(user, action, [tuple(entry)], app=self.app, tool=name)
            changed = _swap(text, swaps)
            return value if changed == text else changed

        return change

    def my_data(self, user):
        """Everything stored about this user. Show it only to them."""
        return self._store.my_data(user)

    def history(self, user):
        """What was masked, when and why. Contains no real values."""
        return self._store.history(user)

    def delete(self, user):
        """Forget this user everywhere the store can reach. Returns a receipt."""
        return self._store.delete(user, keep_log=self.policy.keep_log_after_delete)

    def export(self, user):
        """The user's own data and history as JSON. Give it only to them."""
        return json.dumps({"data": self.my_data(user), "history": self.history(user)}, ensure_ascii=False, indent=2)

    def clean_up(self):
        """Remove what the policy says is too old. Run it once a day."""
        return self._store.clean_up(days_ago(self.policy.keep_values_days), days_ago(self.policy.keep_log_days))

    def _find(self, text, ours=()):
        # A label typed by the user is masked like any other value, so it can
        # never be swapped for real data on the way back.
        typed = [Finding("TEXT", *m.span(), 1.0, "looks like one of our labels") for m in _LABEL.finditer(text)
                 if m.span() not in ours]
        found = find_ids(text, self.policy.find)
        if self._find_names:
            found += [*find_introduced_names(text), *self._find_names(text)]
        if self.policy.when_unsure == "leave":
            found = [f for f in found if f.score >= _SURE]
        return merge([*typed, *found])


def _or_stop(work):
    try:
        return work()
    except Exception:
        pass
    # Raised outside the except block: the original error may quote the text.
    raise MaskError("could not check the data for private details, so it was stopped")


def _swap(text, swaps):
    parts, copied = [], 0
    for start, end, new in swaps:
        parts += [text[copied:start], new]
        copied = end
    return "".join(parts) + text[copied:]


def _kind(label):
    return _LABEL.search(label)[1].upper().rpartition("_")[0]


def _outside(findings, kept, text):
    """Cut the kept parts out of what was found."""
    for start, end in kept:
        pieces = []
        for f in findings:
            if f.end <= start or f.start >= end:
                pieces.append(f)
                continue
            pieces += [replace(f, start=a, end=b) for a, b in ((f.start, start), (end, f.end))
                       if a < b and re.search(r"\w", text[a:b])]
        findings = pieces
    return findings


def _without_prefix(findings, size):
    return [replace(f, start=max(0, f.start - size), end=f.end - size) for f in findings if f.end > size]


def _check(text, user, chat):
    if not isinstance(text, str):
        raise TypeError(f"text must be a string, not {type(text).__name__}")
    _check_ids(user, chat)


def _check_ids(user, chat):
    for name, value in (("user", user), ("chat", chat)):
        if not isinstance(value, str) or not value:
            raise ValueError(f"{name} must be a non-empty string")


def _normal(kind, value):
    """One form for the same value written in different ways."""
    if kind in ("TEXT", "SECRET"):
        return value
    value = clean(value).text
    if kind == "AADHAAR":
        return re.sub(r"\D", "", value)
    if kind == "PHONE":
        digits = re.sub(r"\D", "", value)
        # Two countries can share the last ten digits.
        return digits[-10:] if value[0] != "+" or digits.startswith("91") else "+" + digits
    if kind in ("PAN", "CARD", "IBAN", "NATIONAL_ID"):
        return re.sub(r"[ -]", "", value).upper()
    return " ".join(value.casefold().split())
