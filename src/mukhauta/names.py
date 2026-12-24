"""Find people's names: introductions by rule, the rest with a local model."""
import re
from pathlib import Path

from .types import Finding

_WORD = r"[^\W\d_][\w\u0900-\u0963.'’]*"
# Words that end a name, or show that this is not an introduction at all.
_STOP = (
    r"(?:is|not|on|in|the|a|and|or|but|my|with|from|i|hai|hain|h|he|kya|aur|mera|meri|please|"
    r"missing|required|है|हैं|और|क्या|मेरा|मेरी)(?![\w\u0900-\u097F])"
)
_INTRO = re.compile(
    rf"(?:\bmy (?:full )?name(?: is|'s)|(?<!\bke )\bna+m|(?<![\u0900-\u097F])(?<!के )नाम[:,]?|(?:^|\n)[ \t]*(?:full )?name[ \t]*[:=])[ \t]+"
    rf"(?P<name>(?!{_STOP}){_WORD}(?:[ \t]+(?!{_STOP}){_WORD}){{0,2}})",
    re.I,
)

_LABEL = re.compile(r"<[A-Z]+(?:_[A-Z]+)*_\d+>")
# The English model often takes these for names. They are cut from the edges
# of what it finds, so "meri behen Fatima" becomes "Fatima".
_NOT_NAMES = set(
    "aadhaar aadhar adhaar adhar pan upi paytm phonepe gpay bhim uidai whatsapp kyc ifsc emi otp sim email mail "
    "phone mobile number card loan bank account document documents name naam hi hello hey dear please "
    "mera meri mere mujhe mujhko main hum humara tera teri tum tumhara aap aapka aapki uska uski unka iska yeh ye woh wo "
    "ka ki ke ko se ne pe par mein me tak aur ya hai hain ho hoon tha thi the kya kyu kyun kab kaise kaisa kahan kitna kitne "
    "kar karo karna karni karke kiya kiye karta karti de do dena dijiye diya lo lena liya liye gaya gayi hua hui hoga "
    "bhej bhejo bhejna batao batana bolo bolna dekho dekh sunao chahiye nahi nahin haan abhi kal aaj wala wali "
    "bhai bhaiya behen didi papa mummy beta yaar ji ghar paise rupaye "
    "namaste namaskar dhanyavad dhanyavaad dhanyawad shukriya kripaya kripya theek thik accha achha agar toh jo koi kuch "
    "raha rahi rahe hun sakta sakti sakte bahut jaldi aapko aapke sir madam team agent customer support regards sincerely thanks "
    "respected applicant claimant policyholder seller buyer nominee officer manager executive department principal hr ai good welcome "
    "maam bhi usne aapako apne".split()
)
_NAME_WORD = re.compile(r"[^\W\d_][\w.'’\-]*")


# Where a name is likely, though the English model often misses it there: after "Dear", under "Regards", in front of a
# colon in a chat, or in capitals. A guess only: the multilingual model must agree.
_CAPITAL = r"[A-Z][A-Za-z.'’\-]{0,30}"
_LIKELY = re.compile(
    rf"(?=(?:^[ \t]*|\b(?i:dear|regards|sincerely|thanks|mr|mrs|ms|shri|smt|i am|i'm|this is|name|customer|seller|buyer|student|applicant)\b[ \t.,:\-]{{1,4}})"
    rf"(?P<a>{_CAPITAL}(?:[ \t]{_CAPITAL}){{1,2}})|\b(?P<b>[A-Z]{{2,20}}(?:[ \t][A-Z]{{2,20}}){{1,2}})\b)",
    re.M,
)
_SURE_NAME = re.compile(r"[A-Z][a-z'’\-]+(?: [A-Z][A-Za-z.'’\-]*)+")


def find_introduced_names(text):
    found = []
    for match in _INTRO.finditer(text):
        name = match["name"].rstrip(".'’")
        found.append(Finding("NAME", match.start("name"), match.start("name") + len(name), 0.8, "introduced as a name"))
    return found


def find_again(text, names):
    """Other places where a full name, or one part of a Latin one, comes back in the same text."""
    wanted = set()
    for f in names:
        words = text[f.start:f.end].split()
        if 2 <= len(words) <= 4:
            wanted.add(" ".join(words))
            if _SURE_NAME.fullmatch(text, f.start, f.end):
                wanted.update(w for w in words if len(w) >= 4 and w.isalpha() and w.lower() not in _NOT_NAMES)
    if not wanted:
        return []
    either = "|".join(re.escape(w) for w in sorted(wanted, key=len, reverse=True))
    return [Finding("NAME", *m.span(), 0.8, "a name found elsewhere in the text")
            for m in re.finditer(rf"(?<![\w\u0900-\u0963])(?:{either})(?![\w\u0900-\u0963])", text)
            if not any(f.start <= m.start() and m.end() <= f.end for f in names)]


class PresidioNames:
    """Names found by Presidio with a spaCy model on this machine."""

    def __init__(self, model="en_core_web_lg"):
        try:
            import presidio_analyzer  # noqa: F401
            import spacy.util
        except ImportError:
            raise RuntimeError(
                'Finding names needs language models. Run: pip install "mukhauta[names]" and then: mukhauta setup'
            ) from None

        # Checked first because Presidio would otherwise download it by itself.
        if not spacy.util.is_package(model):
            raise RuntimeError(
                f"The language model {model} is not installed. Run: mukhauta setup"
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
            name = _trim(text, r.start, r.end, _NAME_WORD, _NOT_NAMES)
            if name and re.search(r"[A-Za-z]{2}", text[slice(*name)]):
                found.append(Finding("NAME", *name, round(r.score, 2)))
        return found


# Hindi vowel signs are not \w, so the letters are spelled out. Without this
# the model sees every Hindi word broken into pieces and finds nothing.
_HINDI_WORD = re.compile(r"[\w\u0900-\u0963\u200c\u200d]+(?:[-_][\w\u0900-\u0963]+)*|\S")
_HINDI_LETTER = re.compile(r"[\u0904-\u0939\u0958-\u0961]")
_SENTENCE = re.compile(r"[^।॥!?\n]+[।॥!?]*")
_HINDI_NOT_NAMES = set(
    "मेरा मेरी मेरे मैं मुझे हम हमारा आप आपका आपकी यह वह जी श्री श्रीमती डॉक्टर डॉ नाम नंबर फोन मोबाइल आधार पैन कार्ड "
    "यूपीआई खाता लोन बैंक का की के को ने से में पर और है हैं कल आज भाई बहन पिता माता मां माँ पापा मम्मी बेटा बेटी दोस्त टीचर "
    "किरायेदार आवेदक ग्राहक नमस्ते "
    "मैंने मुझको मुझसे मेरेको हमें हमने हमारी हमारे आपके आपको आपने आपसे उसका उसकी उसके उसने उनका उनकी उनके उन्होंने इसका इसकी इसके "
    "तुम तुम्हारा वे ये कोई कुछ क्या कौन जो और या एजेंट सर मैडम साहब महोदय महोदया आदरणीय प्रिय भवदीय भवदीया आभारी धन्यवाद चैटबॉट सहायक "
    "नॉमिनी उम्मीदवार अधिकारी प्रबंधक मैनेजर टीम सिस्टम जानकारी सेवा कंपनी "
    "माननीय श्रीमान सादर निवेशक अभ्यर्थी अभिभावक आवेदन अपना अपने अपनी भी नया बिल्कुल एआई".split()
)


class HindiNames:
    """Names in Hindi script, found by a small multilingual model on this machine."""

    # From 0.1 to 0.6 gave the same result there. See eval/hindi_cutoff.py.
    # Chosen on templates.txt and holdout.txt, then checked on hindi.txt.
    _CUTOFF = 0.3
    # The model ignores the end of a long text and is weaker on long pieces, so
    # it reads one sentence at a time, and long sentences in overlapping parts.
    _WORDS, _OVERLAP = 30, 8

    def __init__(self, folder=None, threads=2):
        from .models import hindi_folder

        try:
            folder = Path(folder or hindi_folder())
            ready = (folder / "onnx/model_fp16.onnx").exists()
        except OSError:
            ready = False
        if not ready:
            raise RuntimeError("The Hindi name model is not installed. Run: mukhauta setup")
        import onnxruntime
        from gliner import GLiNER

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads  # otherwise it takes every core

        self._model = GLiNER.from_pretrained(
            str(folder),
            load_onnx_model=True,
            load_tokenizer=True,
            onnx_model_file="onnx/model_fp16.onnx",
            session_options=options,
        )
        self._model.data_processor.words_splitter = _split_words

    def __call__(self, text):
        if not _HINDI_LETTER.search(text):
            return []
        found = []
        for start, end, score in self._people(text, list(self._pieces(text))):
            name = _trim(text, start, end, _HINDI_WORD, _HINDI_NOT_NAMES)
            if name and _HINDI_LETTER.search(text, *name):
                found.append(Finding("NAME", *name, round(score, 2)))
        return sorted(set(found), key=lambda f: f.start)


    def around(self, text, places):
        """People in any script, read only in the sentences that touch these places."""
        spans = [(a, b) for a, b in self._pieces(text, any_script=True) if any(a < end and start < b for start, end in places)]
        return [(start, end) for start, end, _ in self._people(text, spans)]

    def _people(self, text, spans):
        for i in range(0, len(spans), 8):
            batch = spans[i:i + 8]
            results = self._model.inference([text[a:b] for a, b in batch], ["person"], threshold=self._CUTOFF)
            for (start, _), people in zip(batch, results):
                for r in people:
                    yield start + r["start"], start + r["end"], r["score"]

    def _pieces(self, text, any_script=False):
        for sentence in _SENTENCE.finditer(text):
            words = list(_HINDI_WORD.finditer(text, *sentence.span()))
            for i in range(0, max(1, len(words) - self._OVERLAP), self._WORDS - self._OVERLAP):
                part = words[i:i + self._WORDS]
                if part and (any_script or _HINDI_LETTER.search(text, part[0].start(), part[-1].end())):
                    yield part[0].start(), part[-1].end()


class AllNames:
    """The default: English and Hinglish names, plus names in Hindi script."""

    def __init__(self):
        self._english, self._hindi = PresidioNames(), HindiNames()

    def __call__(self, text):
        found, unsure = [], []
        for f in self._english(text):
            # The English model takes many Hinglish words for names, so only "Rahul Sharma" is believed at once.
            (found if _SURE_NAME.fullmatch(text, f.start, f.end) else unsure).append(f)
        labels = [m.span() for m in _LABEL.finditer(text)]
        likely = [m.span("a" if m["a"] else "b") for m in _LIKELY.finditer(text)]
        likely = [p for p in likely if not any(_overlap(p, other) for other in [*labels, *((f.start, f.end) for f in found)])]
        places = [*((f.start, f.end) for f in unsure), *likely]
        if places:
            people = self._hindi.around(text, places)
            found += [f for f in unsure if any(_overlap((f.start, f.end), p) for p in people)]
            for person in people:
                if any(_overlap(person, p) for p in likely) and not any(_overlap(person, label) for label in labels):
                    name = _trim(text, *person, _NAME_WORD, _NOT_NAMES)
                    if name:
                        found.append(Finding("NAME", *name, 0.8))
        found += self._hindi(text)
        again = [f for f in find_again(text, found) if not any(_overlap((f.start, f.end), label) for label in labels)]
        return sorted([*found, *again], key=lambda f: f.start)


def _overlap(a, b):
    return a[0] < b[1] and b[0] < a[1]


def _split_words(text):
    return ((m.group(), m.start(), m.end()) for m in _HINDI_WORD.finditer(text))


def _trim(text, start, end, word, not_names):
    """Cut ordinary words off both ends. None if nothing is left."""
    words = list(word.finditer(text, start, end))
    while words and words[0].group().lower() in not_names:
        words.pop(0)
    while words and words[-1].group().lower() in not_names:
        words.pop()
    return (words[0].start(), words[-1].end()) if words else None
