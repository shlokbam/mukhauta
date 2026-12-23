"""Clean-up turns messy typing into plain digits, but remembers original positions."""
import pytest

from mukhauta.clean import clean


def original(text, digits):
    """The piece of the original text that the cleaned digits came from."""
    c = clean(text)
    i = c.text.index(digits)
    start, end = c.span(i, i + len(digits))
    return text[start:end]


def test_plain_text_is_unchanged():
    assert clean("check my loan, please").text == "check my loan, please"


def test_hindi_digits_become_ascii():
    assert clean("९८७६५४३२१०").text == "9876543210"


@pytest.mark.parametrize("words", [
    "nine eight seven six five four three two one zero",
    "nau aath saat chhe paanch chaar teen do ek shunya",
    "नौ आठ सात छह पांच चार तीन दो एक शून्य",
    "Nine-Eight-Seven-Six-Five-Four-Three-Two-One-Zero",
])
def test_number_words_become_digits(words):
    text = f"call {words} now"
    assert "9876543210" in clean(text).text
    assert original(text, "9876543210") == words


def test_double_and_triple():
    text = "nine double eight triple seven six five four three"
    assert clean(text).text == "9887776543"


def test_words_mixed_with_digits():
    assert original("no 98 seven six 543210 ok", "9876543210") == "98 seven six 543210"


def test_ordinary_words_that_sound_like_numbers_are_left_alone():
    for text in ["do one thing", "he sat for two hours", "ek do teen char", "char log aath baje"]:
        assert clean(text).text == text


def test_invisible_characters_are_removed_but_stay_inside_the_span():
    text = "id 9876\u200b5432\u200d10 ok"
    assert original(text, "9876543210") == "9876\u200b5432\u200d10"


def test_positions_after_a_replacement_still_match():
    text = "nine eight seven six five four three two one zero then rahul@ybl"
    assert original(text, "rahul@ybl") == "rahul@ybl"
