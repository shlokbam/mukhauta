"""Fill the templates with made-up values. Same seed, same examples."""
import random
import re
from pathlib import Path

from mukhauta.finders import verhoeff_ok

FILLS = 3
_FIRST = "Rahul Priya Anita Sanjay Fatima Gurpreet Lakshmi Imran Deepak Kavya Joseph Meenakshi".split()
_LAST = "Sharma Patil Desai Iyer Khan Singh Nair Reddy Das Kulkarni Fernandes Banerjee".split()
_HINDI = ["राहुल शर्मा", "प्रिया पाटिल", "अनीता देसाई", "संजय सिंह", "फातिमा खान", "दीपक"]
_HINDI_2 = [
    "अमित वर्मा", "सुनीता यादव", "मोहम्मद आरिफ", "हरप्रीत कौर", "वेंकटेश राव", "रेखा", "नेहा गुप्ता", "अर्जुन",
    "शबाना अंसारी", "विकास दुबे", "गणेश पवार", "ममता चौधरी", "सुब्रमण्यम", "जॉन डिसूजा", "कमला देवी", "रोहित",
]
_EN = "zero one two three four five six seven eight nine".split()
_HG = "shunya ek do teen char paanch chhe saat aath nau".split()
_HI = "शून्य एक दो तीन चार पांच छह सात आठ नौ".split()
_BANKS = ["ybl", "okhdfcbank", "paytm", "oksbi", "newbank"]


def _digits(r, n):
    return "".join(r.choice("0123456789") for _ in range(n))


def _aadhaar(r, good=True):
    # 9999 is UIDAI's test range, so no example is a real person's number.
    while True:
        number = "9999" + _digits(r, 8)
        if verhoeff_ok(number) == good:
            sep = r.choice([" ", "", "-"])
            return sep.join([number[:4], number[4:8], number[8:]])


def _phone(r, plain=False):
    n = r.choice("6789") + _digits(r, 9)
    return n if plain else r.choice([n, f"{n[:5]} {n[5:]}", f"+91 {n}", f"+91-{n[:5]}-{n[5:]}", f"0{n}"])


def _pan(r):
    letters = lambda k: "".join(r.choice("ABCDEFGHJKLMNPRSTUVW") for _ in range(k))
    return letters(3) + "P" + letters(1) + _digits(r, 4) + letters(1)


def _value(slot, r):
    first, last = r.choice(_FIRST), r.choice(_LAST)
    pan = _pan(r)
    return {
        "AADHAAR": lambda: _aadhaar(r),
        "AADHAAR_BAD": lambda: _aadhaar(r, good=False),
        "AADHAAR_HINDI": lambda: _aadhaar(r).translate({48 + i: 0x966 + i for i in range(10)}),
        "PAN": lambda: r.choice([pan, pan, pan.lower()]),
        "PAN_SPACED": lambda: f"{pan[:5]} {pan[5:9]} {pan[9]}",
        "PAN_SPOKEN": lambda: " ".join(pan[:5]) + " " + " ".join(_EN[int(d)] for d in pan[5:9]) + " " + pan[9],
        "PHONE": lambda: _phone(r),
        "PHONE_WORDS": lambda: " ".join(_EN[int(d)] for d in _phone(r, True)),
        "PHONE_HINGLISH": lambda: " ".join(_HG[int(d)] for d in _phone(r, True)),
        "PHONE_HINDI_WORDS": lambda: " ".join(_HI[int(d)] for d in _phone(r, True)),
        "PHONE_HINDI": lambda: _phone(r, True).translate({48 + i: 0x966 + i for i in range(10)}),
        "LANDLINE": lambda: f"0{r.choice(['20', '22', '80'])}-2{_digits(r, 7)}",
        "UPI": lambda: r.choice([first.lower() + _digits(r, 2), _phone(r, True)]) + "@" + r.choice(_BANKS),
        "EMAIL": lambda: f"{first.lower()}.{last.lower()}@example.{r.choice(['com', 'co.in'])}",
        "EMAIL_SPOKEN": lambda: f"{first.lower()} dot {last.lower()} at example dot com",
        "NAME": lambda: r.choice([f"{first} {last}", f"{first} {last}", first]),
        "NAME_LOWER": lambda: f"{first} {last}".lower(),
        "NAME_HI2": lambda: r.choice(_HINDI_2),
        "NAME_HINDI": lambda: r.choice(_HINDI),
    }[slot]()


def load(name="templates.txt"):
    r = random.Random(7)
    examples = []
    for line in Path(__file__).with_name(name).read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        language, template = line.split("|", 1)
        for _ in range(FILLS if "{" in template else 1):
            text, gold = "", []
            for piece in re.split(r"(\{[A-Z_0-9]+\})", template):
                if piece.startswith("{"):
                    value = _value(piece[1:-1], r)
                    gold.append((piece[1:-1], len(text), len(text) + len(value)))
                    text += value
                else:
                    text += piece
            examples.append({"language": language, "text": text, "gold": gold})
    return examples
