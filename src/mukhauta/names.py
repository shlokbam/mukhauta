"""Find people's names: introductions by rule, the rest with a local model."""
import re

from .types import Finding

_WORD = r"[^\W\d_][\w\u0900-\u0963.'’]*"
# Words that end a name, or show that this is not an introduction at all.
_STOP = (
    r"(?:is|not|on|in|the|a|and|or|but|my|with|from|i|hai|hain|h|he|kya|aur|mera|meri|please|"
    r"missing|required|है|हैं|और|क्या|मेरा|मेरी)(?![\w\u0900-\u097F])"
)
_INTRO = re.compile(
    rf"(?:\bmy (?:full )?name(?: is|'s)|\bna+m|(?<![\u0900-\u097F])नाम[:,]?|(?:^|\n)[ \t]*(?:full )?name[ \t]*[:=])[ \t]+"
    rf"(?P<name>(?!{_STOP}){_WORD}(?:[ \t]+(?!{_STOP}){_WORD}){{0,2}})",
    re.I,
)

_LABEL = re.compile(r"<[A-Z]+_\d+>")
# The English model often takes these for names. They are cut from the edges
# of what it finds, so "meri behen Fatima" becomes "Fatima".
_NOT_NAMES = set(
    "aadhaar aadhar adhaar adhar pan upi paytm phonepe gpay bhim uidai whatsapp kyc ifsc emi otp sim email mail "
    "phone mobile number card loan bank account document documents name naam hi hello hey dear please "
    "mera meri mere mujhe mujhko main hum humara tera teri tum tumhara aap aapka aapki uska uski unka iska yeh ye woh wo "
    "ka ki ke ko se ne pe par mein me tak aur ya hai hain ho hoon tha thi the kya kyu kyun kab kaise kaisa kahan kitna kitne "
    "kar karo karna karni karke kiya kiye karta karti de do dena dijiye diya lo lena liya liye gaya gayi hua hui hoga "
    "bhej bhejo bhejna batao batana bolo bolna dekho dekh sunao chahiye nahi nahin haan abhi kal aaj wala wali "
    "bhai bhaiya behen didi papa mummy beta yaar ji ghar paise rupaye".split()
)
_NAME_WORD = re.compile(r"[^\W\d_][\w.'’\-]*")


def find_introduced_names(text):
    found = []
    for match in _INTRO.finditer(text):
        name = match["name"].rstrip(".'’")
        found.append(Finding("NAME", match.start("name"), match.start("name") + len(name), 0.8))
    return found


class PresidioNames:
    """Names found by Presidio with a spaCy model on this machine."""

    def __init__(self, model="en_core_web_lg"):
        import spacy.util

        # Checked first because Presidio would otherwise download it by itself.
        if not spacy.util.is_package(model):
            raise RuntimeError(
                f"The language model {model} is not installed. Run: python -m spacy download {model}"
            )
        from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
        from presidio_analyzer.nlp_engine import NlpEngineProvider
        from presidio_analyzer.predefined_recognizers import SpacyRecognizer

        nlp = NlpEngineProvider(nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": model}],
        }).create_engine()
        registry = RecognizerRegistry(recognizers=[SpacyRecognizer(supported_entities=["PERSON"])])
        self._analyzer = AnalyzerEngine(registry=registry, nlp_engine=nlp)

    def __call__(self, text):
        labels = [m.span() for m in _LABEL.finditer(text)]
        found = []
        for r in self._analyzer.analyze(text=text, language="en", entities=["PERSON"]):
            if any(r.start < end and start < r.end for start, end in labels):
                continue
            words = list(_NAME_WORD.finditer(text, r.start, r.end))
            while words and words[0].group().lower() in _NOT_NAMES:
                words.pop(0)
            while words and words[-1].group().lower() in _NOT_NAMES:
                words.pop()
            if words and re.search(r"[A-Za-z]{2}", words[0].group()):
                found.append(Finding("NAME", words[0].start(), words[-1].end(), round(r.score, 2)))
        return found
