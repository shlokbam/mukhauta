"""Turn messy typing into plain digits while remembering original positions."""
import re
import unicodedata

_WORDS = {
    "0": "zero shunya shoonya sunya शून्य ज़ीरो जीरो",
    "1": "one ek एक वन",
    "2": "two do दो टू",
    "3": "three teen tin तीन थ्री",
    "4": "four char chaar चार फोर",
    "5": "five paanch panch पांच पाँच फाइव",
    "6": "six chhe chhah chah che छह छः छे सिक्स",
    "7": "seven saat sat सात सेवन",
    "8": "eight aath ath आठ एट",
    "9": "nine nau नौ नाइन",
}
_DIGIT = {word: digit for digit, words in _WORDS.items() for word in words.split()}
NUMBER_WORD = "(?:" + "|".join(sorted(_DIGIT, key=len, reverse=True)) + ")"
_REPEAT = {"double": 2, "triple": 3, "डबल": 2, "ट्रिपल": 3}
_INVISIBLE = set("\u200b\u200c\u200d\u2060\ufeff\u00ad")

# Fewer digits than this is ordinary speech ("ek do teen"), not an ID.
_MIN_SPOKEN_DIGITS = 6

# Devanagari vowel signs are not \w, so spell out the block.
_TOKEN = re.compile(r"[A-Za-z]+|[\u0900-\u0963\u0970-\u097F]+|[0-9]+")
_GAP = re.compile(r"[\s,.\-]{1,3}")


class Cleaned:
    """Cleaned text, plus the original start and end of every character."""

    def __init__(self, chars):
        self.text = "".join(c for c, _, _ in chars)
        self._chars = chars

    def span(self, start, end):
        return self._chars[start][1], self._chars[end - 1][2]


def clean(text):
    chars = []
    for i, char in enumerate(text):
        if char in _INVISIBLE:
            continue
        digit = unicodedata.decimal(char, None)
        chars.append((char if digit is None else str(digit), i, i + 1))
    return Cleaned(_join_spoken_digits(chars))


def _join_spoken_digits(chars):
    text = "".join(c for c, _, _ in chars)
    tokens = list(_TOKEN.finditer(text))
    out, copied, i = [], 0, 0
    while i < len(tokens):
        digits, last, spoken = _spoken_run(text, tokens, i)
        if not spoken:
            i = last + 1  # skip the whole run, or long digit runs take forever
            continue
        if len(digits) < _MIN_SPOKEN_DIGITS:
            i += 1
            continue
        start, end = tokens[i].start(), tokens[last].end()
        out += chars[copied:start]
        out += _positioned(digits, chars)
        copied, i = end, last + 1
    return out + chars[copied:]


def _positioned(digits, chars):
    return [(d, chars[start][1], chars[end - 1][2]) for d, start, end in digits]


def _spoken_run(text, tokens, i):
    """Read digits from token i onwards. Returns (digits, last token, any words?)."""
    digits, last, spoken, repeat = [], i, False, None
    previous = None
    for j in range(i, len(tokens)):
        token = tokens[j]
        if previous and not _GAP.fullmatch(text, previous.end(), token.start()):
            break
        previous = token
        word = token.group().lower()
        if repeat is None and word in _REPEAT:
            repeat = (_REPEAT[word], token.start())
            continue
        count, start = repeat or (1, token.start())
        if word in _DIGIT:
            digits += [(_DIGIT[word], start, token.end())] * count
            spoken = True
        elif word.isdigit() and (repeat is None or len(word) == 1):
            if repeat:
                digits += [(word, start, token.end())] * count
            else:
                digits += [(d, token.start() + k, token.start() + k + 1) for k, d in enumerate(word)]
        else:
            break
        last, repeat = j, None
    return digits, last, spoken
