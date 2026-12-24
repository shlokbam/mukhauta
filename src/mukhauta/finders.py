"""Find ID numbers by shape, check digit and nearby words. When unsure, report."""
import re
from dataclasses import replace

from .clean import NUMBER_WORD, clean
from .types import TYPES, Finding

THRESHOLD = 0.5
_HINT = 0.5      # added when a word such as "aadhaar" is nearby
_LOOKALIKE = 0.5  # removed when the number is introduced as an order, amount, etc.
_BEFORE, _AFTER = 40, 25

_HINTS = {
    "AADHAAR": r"\baa?dh+aa?r\b|\badhaa?r\b|\buid(?:ai)?\b|आधार",
    "PAN": r"\bpan\b|permanent account|पैन",
    "PHONE": r"\b(?:tele)?phone\b|\bfone\b|\bmob(?:ile)?\b|\bcall\b|\bwhats?app\b|\bcontact\b|फ़ोन|फोन|मोबाइल|व्हाट्सएप",
    "UPI": r"\bupi\b|\bvpa\b|\bg(?:oogle )?pay\b|\bphonepe\b|\bpaytm\b|\bbhim\b|यूपीआई",
    "CARD": r"\b(?:credit|debit|atm|bank) card\b|\bcard (?:no|number)\b|\bvisa\b|\bmastercard\b|\brupay\b|क्रेडिट|डेबिट"
            r"|(?<!aadhaar )(?<!aadhar )(?<!adhar )(?<!pan )\bcard\b|(?<!आधार )(?<!पैन )कार्ड|\bcvv\b",
    "ACCOUNT": r"\b(?:bank|account|acct|a/c|savings?|balance|passbook|neft|imps|rtgs|emi)\b|बैंक|खात[ाे]|एनईएफटी",
    "IBAN": r"\biban\b|\b(?:recipient|sender|payee|beneficiary)\b",
    "NATIONAL_ID": r"\b(?:dni|nie|nif|nir|insee)\b|codice fiscale|s[ée]curit[ée] sociale|\bnational id\b",
    "SECRET": r"\bpass(?:word|code|phrase|wd)\b|\bpwd\b|\bapi[ _-]?key\b|\bsecret\b|\btoken\b|पासवर्ड",
}
_HINTS = {kind: re.compile(pattern, re.I) for kind, pattern in _HINTS.items()}

# Only counts when it sits right in front: "order no: 987..." but not
# "about my order, call 987...".
_LOOKALIKE_BEFORE = re.compile(
    r"(?:₹|\brs\.?|\binr|\b(?:order|invoice|bill|transaction|txn|tracking|awb|ticket|booking|sku|ref(?:erence)?|utr|pnr)\b"
    r"(?:\s*(?:id|no|number|num|ref|ka|is|model)\b\.?|\s*[:#=\-])*)\s*$",
    re.I,
)

_UPI_BANKS = set(
    "ybl ibl axl paytm ptyes ptsbi pthdfc ptaxis upi okaxis okhdfcbank okicici oksbi apl yapl "
    "sbi icici hdfcbank axisbank kotak idfcbank barodampay pnb cnrb unionbank indus federal "
    "airtel jio fbl rbl yesbank waicici wahdfcbank waaxis wasbi".split()
)


def _score_aadhaar(match):
    digits = re.sub(r"\D", "", match.group())
    tidy = re.fullmatch(r"\d{12}|\d{4}([ -])\d{4}\1\d{4}", match.group())
    good = len(digits) == 12 and digits[0] in "23456789" and verhoeff_ok(digits)
    if good:
        return 0.9 if tidy else 0.4
    return 0.5 if tidy and len(match.group()) == 14 else 0.1


def _score_pan(match):
    value = match.group()
    if re.fullmatch(r"[A-Za-z]{5}\d{4}[A-Za-z]", value):
        return 0.9 if value[3].upper() in "ABCFGHJLPT" else 0.8
    if re.fullmatch(r"[A-Z]{5}[ -]?\d{4}[ -]?[A-Z]", value):
        return 0.7
    return 0.1


def _score_phone(match):
    number = match["number"]
    tidy = re.fullmatch(r"\d{10}|\d{5}[ -]\d{5}|\d{3}[ -]\d{3}[ -]\d{4}|\d{4}[ -]\d{3}[ -]\d{3}", number)
    if match["prefix"].startswith("+"):
        return 0.95
    return 0.7 if tidy else 0.2


def _score_card(match):
    value = match.group()
    digits = re.sub(r"\D", "", value)
    right_length = len(digits) == 16 or digits[:2] in ("34", "37") and len(digits) == 15
    if digits[0] in "23456" and _luhn_ok(digits):
        return 0.9 if right_length else 0.4
    return 0.5 if len(digits) == 16 and len(value) == 19 else 0.1


def _half_hidden(*lengths):
    """XXXX XXXX 1234: the length says what it was. A nearby word can say it too."""
    return lambda match: 0.9 if len(re.sub(r"[ -]", "", match.group())) in lengths else 0


def _score_secret(match):
    start = match.start("value")
    return 0 if _LOOKALIKE_BEFORE.search(match.string[max(0, start - _BEFORE):start]) else 0.9


def _score_iban(match):
    value = match.group().replace(" ", "").upper()
    number = "".join(str(int(c, 36)) for c in value[4:] + value[:4])
    return 0.95 if int(number) % 97 == 1 else 0.1


def _score_national_id(match):
    value = re.sub(r"[ -]", "", match.group()).upper()
    if len(value) == 16:  # Italy: the shape alone is rare enough
        good = True
    elif len(value) == 15:  # France
        good = 97 - int(value[:13]) % 97 == int(value[13:])
    else:  # Spain
        number = value[:-1].translate(str.maketrans("XYZ", "012"))
        good = "TRWAGMYFPDXBNJZSQVHLCKE"[int(number) % 23] == value[-1]
    return 0.9 if good else 0.1


def _score_foreign_phone(match):
    return 0.8 if 8 <= len(re.sub(r"\D", "", match.group())) <= 15 else 0.1


def _score_upi(match):
    return 0.95 if match["bank"].lower() in _UPI_BANKS else 0.6


_IBAN_LENGTHS = {
    "AT": 20, "BE": 16, "BG": 22, "CH": 21, "CY": 28, "CZ": 24, "DE": 22, "DK": 18, "EE": 20, "ES": 24, "FI": 18,
    "FR": 27, "GB": 22, "GR": 27, "HR": 21, "HU": 28, "IE": 22, "IS": 26, "IT": 27, "LI": 21, "LT": 20, "LU": 20,
    "LV": 21, "MC": 27, "MT": 31, "NL": 18, "NO": 15, "PL": 28, "PT": 25, "RO": 24, "SE": 24, "SI": 19, "SK": 24,
}
_IBAN = "|".join(rf"{country}\d\d(?: ?[A-Z0-9]){{{size - 4}}}" for country, size in _IBAN_LENGTHS.items())

# A group of exactly four digits right beside a match means a 16-digit card.
_NO_CARD_BEFORE = r"(?<!(?<!\d)\d{4}[ -])"
_NO_CARD_AFTER = r"(?![ -]\d{4}(?!\d))"

_SAID_DOT = r"(?: dot | ?[\[(]dot[\])] ?)"
_DOT = rf"(?:{_SAID_DOT}|\.)"
_NOT_A_SITE = r"(?!(?:the|a|an|this|that|my|your|his|her|our|their|each|every)\b)"

# Keys that say what they are.
_KEYS = (
    r"(?:gsk|gh[pousr]|github_pat|hf|npm|(?:sk|rk|rzp)_(?:live|test))_\w{14,250}"
    r"|sk-[\w\-]{20,250}|glpat-[\w\-]{16,64}|xox[abeprs]-[\w\-]{10,250}|A[KS]IA[A-Z0-9]{16}|AIza[\w\-]{35}"
    r"|eyJ[\w\-]{8,2000}\.eyJ[\w\-]{8,4000}\.[\w\-]{8,1000}"
)

# Values with no shape of their own, right after the words that name them: "passport_number: M1234567".
_IS = r"(?:[\s_]*(?:\b|_)(?:no|num|number|is|hai|नंबर|नं|संख्या|है)(?![^\W_])|[\s_]*[\"']?[.:#=\-])*[\s_]*[\"']?"


def _named(words, value):
    return rf"(?i)(?<![^\W_])(?:{words})(?![^\W_]){_IS}(?P<value>{value})(?!\w)"


_CODE = r"otp|ओटीपी|one[ _-]?time[ _](?:password|code|pin)|(?:security|verification|login)[ _]code|cvv|(?:upi|atm)[ _]pin"

_HALF_HIDDEN = [
    r"(?<![\w*•])(?:\d{4,6}[ -]?)?(?:[xX*•][ -]?){4,14}\d{2,4}(?![\w*])",
    r"(?<!\w)[xX]{2,3}\d{3,4}(?!\w)",
]

_FINDERS = [
    ("PASSPORT", lambda match: 0.8, [_named("passport", r"[A-Z]{1,3}\d{6,8}")]),
    ("PASSPORT", lambda match: 0.6, [r"(?<![\w@/\-])[A-PR-WY]\d{7}(?!\w)"]),  # the shape of an Indian passport number
    ("AADHAAR", _half_hidden(12), _HALF_HIDDEN),
    ("CARD", _half_hidden(15, 16), _HALF_HIDDEN),
    ("ACCOUNT", lambda match: 0.5, _HALF_HIDDEN),
    ("ACCOUNT", lambda match: 0, [r"(?<![\w+.])\d{9,18}(?!\w)"]),  # only near a word such as "bank"
    ("ACCOUNT", lambda match: 0.8, [_named(r"account|acct|a/c|खात[ाे]", r"\d{9,18}")]),
    ("NATIONAL_ID", lambda match: 0.7, [_named(r"(?<!order )(?<!order_)id[ _](?:no|number)", r"(?=[A-Z]*\d)[A-Z\d]{6,15}")]),
    ("PHONE", lambda match: 0.8, [_named("(?:tele)?phone|mobile", r"\(?\d{3}\)?[ .\-]\d{3}[ .\-]\d{4}")]),
    ("SECRET", _score_secret, [
        _named(_CODE, r"\d{3,8}"),
        rf"(?i)(?<!\w)(?P<value>\d{{4,8}}) (?:is|hai) (?:(?:your|the|my|mera|aapka) )?(?:{_CODE})(?!\w)",
        rf"(?i)(?<![^\W_])(?:otp|ओटीपी)(?![^\W_])[^\d\n.]{{1,30}}(?<!\d)(?P<value>\d{{6}}|(?!19|20)\d{{4}})(?![\w\-]|[ .,]\d)",
        _named(r"secret[ _](?:key|code)", r"(?=[A-Z]*\d)[A-Z\d]{4,64}"),
    ]),
    ("SECRET", lambda match: 0.99, [
        rf"(?<![\w\-])(?:{_KEYS})(?![\w\-])",
        r"-----BEGIN [A-Z ]{0,30}PRIVATE KEY-----[^-]{0,8000}(?:-----END [A-Z ]{0,30}PRIVATE KEY-----)?",
    ]),
    # Letters and digits together: masked only near a word such as "password".
    ("SECRET", lambda match: 0, [r"(?<!\S)(?=\S{0,64}\d)(?=\S{0,64}[^\W\d_])[^\s<>,;\"'`]{7,127}[^\s<>,;\"'`.:!?)]"]),
    ("AADHAAR", _score_aadhaar, [
        rf"(?<![\w+])(?<!\d[.,]){_NO_CARD_BEFORE}\d{{4}}([ -])\d{{4}}\1\d{{4}}(?!\w){_NO_CARD_AFTER}",
        r"(?<![\w+])\d{11,13}(?!\w)",
        rf"(?<![\w+]){_NO_CARD_BEFORE}\d(?:[ -]?\d){{10,12}}(?!\w){_NO_CARD_AFTER}",
    ]),
    ("PAN", _score_pan, [
        r"(?<![\w@])[A-Za-z]{5}[ -]?\d{4}[ -]?[A-Za-z](?![\w@])",
        r"(?<![\w@])[A-Za-z]{4,6}\d{3,5}[A-Za-z](?![\w@])",
    ]),
    ("PAN", lambda match: 0.9, [
        rf"(?i)(?<!\w)[a-z](?:[ \-][a-z]){{4}}(?:[ \-](?:\d|{NUMBER_WORD})){{4}}[ \-][a-z](?!\w)",
    ]),
    ("PHONE", _score_phone, [
        r"(?<![\w+])(?P<prefix>(?:\+?91[ -]?|0)?)(?P<number>[6-9]\d(?:[ -]?\d){8})(?![\w@])",
    ]),
    ("PHONE", lambda match: 0.9, [r"(?i)(?<=%2B)91[6-9]\d{9}(?!\d)"]),  # a plus sign inside a link
    ("PHONE", _score_foreign_phone, [r"(?<![\w+])\+(?!91)\d{1,3}(?:[ .\-]?\(?\d{1,4}\)?){2,6}(?!\w)"]),
    ("CARD", _score_card, [
        r"(?<![\w+])\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?!\w)",
        r"(?<![\w+])\d{4}([ -])\d{6}\1\d{5}(?!\w)",
        r"(?<![\w+])\d{13,19}(?!\w)",
    ]),
    ("IBAN", _score_iban, [
        rf"(?i)(?<!\w)(?:{_IBAN})(?!\w)",
        r"(?<!\w)[A-Z]{2}\d{2}(?=[A-Z]*\d)[A-Z\d]{11,30}(?!\w)",  # any country, only near a word such as "recipient"
    ]),
    ("NATIONAL_ID", _score_national_id, [
        r"(?i)(?<!\w)(?:\d{8}|[XYZ]-?\d{7})-?[A-Z](?!\w)",
        r"(?i)(?<!\w)[A-Z]{6}\d\d[A-EHLMPRST]\d\d[A-Z]\d{3}[A-Z](?!\w)",
        r"(?<!\w)[12](?: ?\d\d){3} ?\d{3} ?\d{3} ?\d\d(?!\w)",
    ]),
    ("PHONE", lambda match: 0.6, [r"(?<![\w+])0\d{2,4}[ -]\d{6,8}(?!\w)"]),
    ("UPI", _score_upi, [r"(?<![\w.\-])[\w.\-]{2,}@(?P<bank>[A-Za-z]{2,})(?![\w-])(?!\.\w)"]),
    ("EMAIL", lambda match: 0.95, [r"(?<![\w.+\-])[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)*\.[^\W\d_]{2,}"]),
    ("EMAIL", lambda match: 0.8, [
        rf"(?i)(?<![\w.+\-])[\w.+\-]+(?:{_SAID_DOT}[\w.+\-]+)*(?: at | ?[\[(]at[\])] ?){_NOT_A_SITE}[\w\-]+(?:{_DOT}[\w\-]+)*?"
        rf"(?:{_DOT}(?:com|in|org|net|edu|gov|io|co)){{1,2}}(?!\w)",
    ]),
]
_FINDERS = [(kind, score, [re.compile(p) for p in patterns]) for kind, score, patterns in _FINDERS]


def find_ids(text, types=TYPES):
    cleaned = clean(text)
    found = []
    for kind, score, patterns in _FINDERS:
        if kind not in types:
            continue
        for pattern in patterns:
            for match in pattern.finditer(cleaned.text):
                named = "value" in pattern.groupindex
                span = match.span("value" if named else 0)
                nearby = 0 if named else _nearby(kind, cleaned.text, *span)
                total = score(match) + nearby
                if total >= THRESHOLD:
                    why = "the words before it" if named else _why(kind, match.group(), nearby > 0)
                    found.append(Finding(kind, *cleaned.span(*span), round(min(total, 1.0), 2), why))
    return merge(found)


def _why(kind, value, hint):
    reasons = ["shape"]
    if kind == "AADHAAR" and verhoeff_ok(re.sub(r"\D", "", value)):
        reasons.append("check digit")
    if hint:
        reasons.append("nearby word")
    return " and ".join(reasons)


def _nearby(kind, text, start, end):
    before, after = text[max(0, start - _BEFORE):start], text[end:end + _AFTER]
    hint = _HINTS.get(kind)
    # Many other long numbers stand near the word "bank".
    if kind == "ACCOUNT" and _LOOKALIKE_BEFORE.search(before):
        return -_LOOKALIKE
    if hint and (hint.search(before) or hint.search(after)):
        return _HINT
    return -_LOOKALIKE if _LOOKALIKE_BEFORE.search(before) else 0


def _covers_a_name(finding, *both):
    """A number said aloud can look like a name to the model. The number is the better label."""
    return finding.type != "NAME" and any(
        o.type == "NAME" and finding.start <= o.start and o.end <= finding.end for o in both)


def merge(findings):
    """Join overlapping findings. The strongest names it; all of the text is covered."""
    merged = []
    for f in sorted(findings, key=lambda f: (f.start, -f.end)):
        if merged and f.start < merged[-1].end:
            last = merged[-1]
            best = max(last, f, key=lambda x: (_covers_a_name(x, last, f), x.score, x.end - x.start))
            merged[-1] = replace(best, start=last.start, end=max(last.end, f.end))
        else:
            merged.append(f)
    return merged


_D = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],
      [4,0,1,2,3,9,5,6,7,8],[5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],
      [8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
_P = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],
      [9,4,5,3,1,2,6,8,7,0],[4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]


def _luhn_ok(digits):
    doubled = [int(d) * (1 + i % 2) for i, d in enumerate(reversed(digits))]
    return sum(d - 9 if d > 9 else d for d in doubled) % 10 == 0


def verhoeff_ok(digits):
    """Aadhaar's check digit. Catches any single wrong digit and most swaps."""
    check = 0
    for i, digit in enumerate(reversed(digits)):
        check = _D[check][_P[i % 8][int(digit)]]
    return check == 0
