import time

import pytest

from mukhauta.finders import merge
from mukhauta.types import Finding
from mukhauta.names import _LIKELY, AllNames, HindiNames, PresidioNames, find_again, find_introduced_names


def names(finder, text):
    return [text[f.start:f.end] for f in finder(text)]


@pytest.mark.parametrize("text,name", [
    ("My name is Rahul Sharma and I need a loan", "Rahul Sharma"),
    ("mera naam rahul sharma hai", "rahul sharma"),
    ("Mera naam Priya hai, PAN bhejun?", "Priya"),
    ("मेरा नाम राहुल शर्मा है", "राहुल शर्मा"),
    ("नाम राहुल शर्मा, मोबाइल", "राहुल शर्मा"),
    ("naam Rahul Sharma hai", "Rahul Sharma"),
    ("Name: Anita Desai\nCity: Pune", "Anita Desai"),
])
def test_introduced_names(text, name):
    assert names(find_introduced_names, text) == [name]


@pytest.mark.parametrize("text", [
    "what is the name of this bank?", "file name is missing", "my name is not on the list", "mera naam kya hai", "आपका नाम क्या है", "बैंक के नाम एक पत्र लिखो", "bank ke naam ek letter likho",
])
def test_not_an_introduction(text):
    assert names(find_introduced_names, text) == []


@pytest.fixture(scope="module")
def presidio():
    return PresidioNames()


@pytest.mark.model
def test_model_finds_a_name_without_an_introduction(presidio):
    assert names(presidio, "Please send the report to Rahul Sharma by Monday.") == ["Rahul Sharma"]


@pytest.mark.model
def test_model_does_not_call_our_own_words_names(presidio):
    for text in ["My Aadhaar is linked", "Mera PAN card", "Send it on Paytm UPI", "Aadhaar"]:
        assert names(presidio, text) == []


@pytest.mark.model
@pytest.mark.parametrize("text,expected", [
    ("mera number hai, call karna", []),
    ("loan ke liye kya documents chahiye?", []),
    ("Email the statement to me", []),
    ("Rahul Patil ka loan approve hua kya?", ["Rahul Patil"]),
])
def test_common_hinglish_words_are_not_names(presidio, text, expected):
    assert names(presidio, text) == expected


def test_missing_model_gives_a_clear_error():
    with pytest.raises(RuntimeError, match="en_core_web_nope"):
        PresidioNames(model="en_core_web_nope")


@pytest.fixture(scope="module")
def hindi():
    return HindiNames()


@pytest.mark.model
@pytest.mark.parametrize("text,expected", [
    ("राहुल शर्मा का लोन पास हुआ क्या?", ["राहुल शर्मा"]),
    ("मैं फातिमा खान बोल रहा हूँ", ["फातिमा खान"]),
    ("मेरा आधार लिंक नहीं है", []),
    ("दिल्ली से मुंबई कितनी दूर है?", []),
])
def test_hindi_names(hindi, text, expected):
    assert names(hindi, text) == expected


@pytest.mark.model
@pytest.mark.parametrize("filler", [50, 150, 400, 1500])
def test_hindi_name_deep_in_a_long_message_is_found(hindi, filler):
    text = "यह एक लंबा संदेश है। " * (filler // 5) + "राहुल शर्मा का लोन पास हुआ क्या?"
    assert "राहुल शर्मा" in names(hindi, text)


@pytest.mark.model
def test_both_scripts_in_one_message():
    finder = AllNames()
    assert names(finder, "Rahul Sharma called. प्रिया पाटिल का लोन पास हुआ क्या?") == ["Rahul Sharma", "प्रिया पाटिल"]


def test_missing_hindi_model_gives_a_clear_error(tmp_path):
    with pytest.raises(RuntimeError, match="mukhauta setup"):
        HindiNames(folder=tmp_path / "nope")


@pytest.mark.model
def test_hindi_model_is_skipped_without_hindi_letters(hindi):
    hindi._model = None  # would crash if used
    assert names(hindi, "call ९८७६५४३२१० now") == []




@pytest.fixture(scope="module")
def everyone():
    return AllNames()


@pytest.mark.model
@pytest.mark.parametrize("text, expected", [
    ("Dear Chameli Mann,\n\nI am writing about my loan.", ["Chameli Mann"]),
    ("Please help.\n\nRegards,\nKanakalata Poddar", ["Kanakalata Poddar"]),
    ("Sriyanka Rane: Yes, I have the link.\nBaishali Nanda: Okay.", ["Sriyanka Rane", "Baishali Nanda"]),
    ("Seller Name: Ismat Chawla\nAddress: H.No. 13", ["Ismat Chawla"]),
    ("Seller SAVITA BHATIA ka PAN chahiye", ["SAVITA BHATIA"]),
    ("Dear Customer Support,\nAccount Number: pending\nDate Of Birth: later\nHome Loan: rejected", []),
    ("theek hai, kripaya jaldi karein, dhanyavaad", []),
    ("Agar aapko koi dikkat ho toh batayein, main dikha raha hun", []),
    ("एजेंट: आपके खाते में दिक्कत है। मैंने देखा, सर।", []),
    ("rahul ka phone band hai", ["rahul"]),
])
def test_names_in_everyday_messages(everyone, text, expected):
    found = merge(everyone(text))
    assert sorted({text[f.start:f.end] for f in found}) == sorted(expected)


def test_likely_places_stay_fast():
    for text in ["A" * 20000, "Aa " * 7000, "AB " * 7000, "Dear " * 4000, " " * 20000, "A.'" * 7000]:
        start = time.perf_counter()
        list(_LIKELY.finditer(text))
        assert time.perf_counter() - start < 1


@pytest.mark.parametrize("text, expected", [
    ("Rashi Sarangi: hi. Thanks, Rashi. Mrs Sarangi's rashi", ["Rashi", "Sarangi"]),
    ("Rashi Sarangi and Rashi Sarangi", ["Rashi Sarangi"]),
    ("Rashi Sarangi met Rashika", []),
    ("शिखा बेदी का लोन। शिखा बेदी को बताओ", ["शिखा बेदी"]),
    ("वैभव", []),
])
def test_a_known_name_is_found_again(text, expected):
    first = "Rashi Sarangi" if "Rashi" in text else "शिखा बेदी" if "शिखा" in text else "वैभव"
    again = find_again(text, [Finding("NAME", 0, len(first), 0.9)])
    assert [text[f.start:f.end] for f in again if f.start >= len(first)] == expected
