"""ID finders. Aadhaar examples use UIDAI's 9999 test range; everything is made up."""
import time

import pytest

from mukhauta.finders import find_ids, verhoeff_ok


def found(text):
    return [(f.type, text[f.start:f.end]) for f in find_ids(text)]


def test_check_digit():
    assert verhoeff_ok("999999990019")
    assert not verhoeff_ok("999999990018")
    assert not verhoeff_ok("999999990109")  # swapped digits


@pytest.mark.parametrize("value", ["999999990019", "9999 9999 0019", "9999-9999-0019", "९९९९ ९९९९ ००१९"])
def test_aadhaar_with_good_check_digit_needs_no_hint(value):
    assert found(f"here: {value}.") == [("AADHAAR", value)]


@pytest.mark.parametrize("text,value", [
    ("My Aadhaar is 123456789012", "123456789012"),
    ("mera adhar no 999999990018 hai", "999999990018"),
    ("मेरा आधार 999999990018 है", "999999990018"),
    ("aadhar 99 99 99 99 00 18", "99 99 99 99 00 18"),
    ("aadhaar number 99999999001", "99999999001"),       # one digit missing
    ("aadhaar number 9999999900199", "9999999900199"),   # one digit extra
])
def test_mistyped_aadhaar_is_masked_when_the_word_is_nearby(text, value):
    assert found(text) == [("AADHAAR", value)]


def test_aadhaar_shape_without_good_check_digit_is_masked_when_unsure():
    assert found("it is 1234 5678 9012") == [("AADHAAR", "1234 5678 9012")]


@pytest.mark.parametrize("text", [
    "Order ID 999999990019 shipped",
    "order no: 9876543210",
    "invoice number 987654321012",
    "Transaction ref 9876543210",
    "paid ₹9876543210",
    "Rs. 9876543210 crore",
    "123456789012 rows",
    "in 2024 we sold 15000 units at 499 each",
    "hello 1234 a",
    "SKU MODEL1234X",
    "follow @rahul on X",
    "version 1.2.3 build 20241201",
])
def test_lookalikes_are_left_alone(text):
    assert found(text) == []


def test_order_nearby_does_not_hide_a_phone():
    assert found("about my order, call 9876543210") == [("PHONE", "9876543210")]


def test_card_number_is_not_cut_into_an_aadhaar():
    assert found("4111 1111 1111 1111") == []


@pytest.mark.parametrize("value", ["ABCPE1234F", "ABCDE1234F", "abcpe1234f", "ABCPE 1234 F", "ABCPE-1234-F"])
def test_pan(value):
    assert found(f"it is {value} ok") == [("PAN", value)]


@pytest.mark.parametrize("text,value", [
    ("mera PAN abcpe 1234 f hai", "abcpe 1234 f"),
    ("pan card ABCP1234F", "ABCP1234F"),
    ("पैन ABCPE12345F", "ABCPE12345F"),
])
def test_messy_pan_is_masked_when_the_word_is_nearby(text, value):
    assert found(text) == [("PAN", value)]


@pytest.mark.parametrize("value", ["rahul@ybl", "rahul.k-9@okhdfcbank", "9876543210@paytm", "rahul99@newbank"])
def test_upi(value):
    assert found(f"pay {value} today") == [("UPI", value)]


@pytest.mark.parametrize("value", ["rahul@example.com", "r.k+loan@mail.example.co.in"])
def test_email(value):
    assert found(f"write to {value}.") == [("EMAIL", value)]


@pytest.mark.parametrize("value", [
    "9876543210", "98765 43210", "98765-43210", "987 654 3210", "+91 9876543210",
    "+91-98765-43210", "919876543210", "09876543210", "९८७६५४३२१०",
    "nau aath saat chhe paanch chaar teen do ek shunya", "020-25501234",
])
def test_phone(value):
    assert found(f"it is {value} ok") == [("PHONE", value)]


def test_oddly_spaced_phone_needs_a_hint():
    assert found("mobile 98 76 54 32 10") == [("PHONE", "98 76 54 32 10")]
    assert found("scores 98 76 54 32 10") == []


def test_many_ids_side_by_side():
    text = "aadhaar 9999 9999 0019 9876543210 ABCPE1234F, rahul@ybl"
    assert [t for t, _ in found(text)] == ["AADHAAR", "PHONE", "PAN", "UPI"]
    text = "9876543210 9999 9999 0019"
    assert found(text) == [("PHONE", "9876543210"), ("AADHAAR", "9999 9999 0019")]


def test_findings_never_overlap_and_are_in_order():
    fs = find_ids("9876543210@paytm aadhaar 999999990019 +91 98765 43210")
    assert all(a.end <= b.start for a, b in zip(fs, fs[1:]))
    assert all(0 < f.score <= 1 for f in fs)


@pytest.mark.parametrize("value", ["A B C P E one two three four F", "a b c p e 1 2 3 4 f", "A-B-C-P-E ek do teen char F"])
def test_pan_spelled_out(value):
    assert found(f"it is {value}, ok") == [("PAN", value)]


@pytest.mark.parametrize("value", ["rahul dot sharma at example dot com", "rahul at example dot co dot in", "rahul [at] example [dot] com"])
def test_email_spelled_out(value):
    assert found(f"write to {value} please") == [("EMAIL", value)]


def test_at_and_dot_in_a_normal_sentence():
    assert found("look at the dot in the middle") == []


@pytest.mark.parametrize("piece", ["a", "a.", "a dot ", "a-", "9 ", "99999", "- ", "nine ", "a@", "a b ", "+91 ", "double "])
def test_long_hostile_text_is_quick(piece):
    text = piece * (20_000 // len(piece))
    start = time.perf_counter()
    find_ids(text)
    assert time.perf_counter() - start < 2


@pytest.mark.parametrize("text,why", [
    ("it is 999999990019", "check digit"), ("aadhaar 999999990018", "nearby word"), ("it is ABCPE1234F", "shape"),
])
def test_findings_say_why(text, why):
    assert why in find_ids(text)[0].why
