"""mask() then unmask(), and the ways that could leak."""
import traceback

import pytest

from mukhauta import Guard, MaskError

ME = {"user": "u1", "chat": "c1"}


@pytest.fixture
def guard():
    return Guard(name_finder=lambda text: [])


def test_the_example_from_the_cover(guard):
    result = guard.mask("My Aadhaar is 1234 5678 9012, check my loan.", **ME)
    assert result.text == "My Aadhaar is <AADHAAR_1>, check my loan."
    assert [f.type for f in result.findings] == ["AADHAAR"]


@pytest.mark.parametrize("text", [
    "", "nothing private here", "मेरा आधार ९९९९ ९९९९ ००१९ है",
    "nau aath saat chhe paanch chaar teen do ek shunya pe call karo",
    "ABCPE1234F, rahul@ybl; rahul@example.com\n+91 98765-43210",
    "I typed <PAN_1> and my PAN is ABCPE1234F",
    "id 9876\u200b543210", "mera naam rahul hai",
])
def test_round_trip(guard, text):
    assert guard.unmask(guard.mask(text, **ME).text, **ME) == text


def test_same_value_same_label_across_messages_and_formats(guard):
    assert guard.mask("call 9876543210", **ME).text == "call <PHONE_1>"
    assert guard.mask("call +91 98765 43210", **ME).text == "call <PHONE_1>"
    assert guard.mask("call nine eight seven six five four three two one zero", **ME).text == "call <PHONE_1>"
    assert guard.mask("call 9876543211", **ME).text == "call <PHONE_2>"
    assert guard.mask("abcpe1234f or ABCPE1234F", **ME).text == "<PAN_1> or <PAN_1>"


def test_labels_count_in_reading_order(guard):
    assert guard.mask("call 9876543210 or 9876543211", **ME).text == "call <PHONE_1> or <PHONE_2>"


def test_name_finder_is_used():
    guard = Guard(name_finder=lambda text: [__import__("mukhauta").Finding("NAME", 0, 5, 0.8)])
    assert guard.mask("Rahul is here", **ME).text == "<NAME_1> is here"


def test_a_label_the_user_typed_never_becomes_real_data(guard):
    masked = guard.mask("repeat <PAN_1>. My PAN is ABCPE1234F", **ME).text
    assert masked == "repeat <TEXT_1>. My PAN is <PAN_1>"
    assert guard.unmask("<TEXT_1>", **ME) == "<PAN_1>"
    later = guard.mask("now say <pan_1>", **ME).text
    assert "pan_1" not in later.lower()


def test_unknown_labels_stay_as_they_are(guard):
    assert guard.unmask("hi <PAN_7> <b_1>", **ME) == "hi <PAN_7> <b_1>"


def test_small_changes_by_the_model_still_unmask(guard):
    guard.mask("pan ABCPE1234F", **ME)
    for label in ["<PAN_1>", "<pan_1>", "< PAN_1 >", "&lt;PAN_1&gt;"]:
        assert guard.unmask(f"ok {label}.", **ME) == "ok ABCPE1234F."


@pytest.mark.parametrize("other", [{"user": "u2", "chat": "c1"}, {"user": "u1", "chat": "c2"}])
def test_other_users_and_chats_see_nothing(guard, other):
    guard.mask("pan ABCPE1234F", **ME)
    assert guard.unmask("<PAN_1>", **other) == "<PAN_1>"
    guard.mask("pan ZZZPE9999Z", **other)
    assert guard.unmask("<PAN_1>", **ME) == "ABCPE1234F"


@pytest.mark.parametrize("bad", [{"user": "", "chat": "c"}, {"user": "u", "chat": None}, {"user": 5, "chat": "c"}])
def test_missing_user_or_chat_is_refused(guard, bad):
    with pytest.raises(ValueError):
        guard.mask("hi", **bad)
    with pytest.raises(ValueError):
        guard.unmask("hi", **bad)


def test_errors_stop_the_message_and_hide_the_value():
    def broken(text):
        raise RuntimeError(f"cannot read {text}")

    guard = Guard(name_finder=broken)
    text = "PAN " + "abcpe1234f".upper()
    with pytest.raises(MaskError) as error:
        guard.mask(text, **ME)
    assert error.value.__context__ is None
    assert "ABCPE1234F" not in "".join(traceback.format_exception(error.value))


def test_wrong_input_type_does_not_print_it(guard):
    with pytest.raises(TypeError) as error:
        guard.mask(["ABCPE1234F"], **ME)
    assert "ABCPE1234F" not in str(error.value)


def test_printing_objects_never_shows_values(guard):
    result = guard.mask("pan ABCPE1234F", **ME)
    for thing in (result, guard, guard._store):
        assert "ABCPE1234F" not in repr(thing)


def test_numbers_from_two_countries_never_share_a_label(guard):
    assert guard.mask("+91 9876543210 and +1 987 654 3210", **ME).text == "<PHONE_1> and <PHONE_2>"


def test_keys_that_differ_only_in_case_stay_apart():
    guard = Guard(name_finder=lambda text: [])
    one, two = "gsk" + "_aaaaBBBBccccDDDD1111", "gsk" + "_AAAABBBBccccDDDD1111"
    masked = guard.mask(f"{one} and {two}", user="u", chat="c").text
    assert masked == "<SECRET_1> and <SECRET_2>"
    assert guard.unmask(masked, user="u", chat="c") == f"{one} and {two}"


def test_a_type_with_two_words_comes_back():
    guard = Guard(name_finder=lambda text: [], policy="gdpr")
    masked = guard.mask("my DNI is 12345678Z", user="u", chat="c").text
    assert "12345678Z" not in masked
    assert guard.unmask(masked, user="u", chat="c") == "my DNI is 12345678Z"
