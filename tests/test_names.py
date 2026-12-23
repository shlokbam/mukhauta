import pytest

from mukhauta.names import PresidioNames, find_introduced_names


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
    "what is the name of this bank?", "file name is missing", "my name is not on the list", "mera naam kya hai", "आपका नाम क्या है",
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
