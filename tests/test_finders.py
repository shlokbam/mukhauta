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


@pytest.mark.parametrize("value", ["4111 1111 1111 1111", "4111111111111111", "5555-5555-5555-4444", "3782 822463 10005"])
def test_card(value):
    assert found(f"it is {value} ok") == [("CARD", value)]


def test_mistyped_card_needs_the_shape_or_a_hint():
    assert found("it is 4111 1111 1111 1112") == [("CARD", "4111 1111 1111 1112")]
    assert found("credit card 4111111111111112") == [("CARD", "4111111111111112")]
    assert found("serial 4111111111111112") == []


def test_types_limits_the_search():
    text = "aadhaar 9999 9999 0019 pan ABCPE1234F"
    assert [f.type for f in find_ids(text, {"PAN"})] == ["PAN"]


@pytest.mark.parametrize("value", [
    "DE89 3704 0044 0532 0130 00", "DE89370400440532013000", "GB82 WEST 1234 5698 7654 32", "fr1420041010050500013m02606",
])
def test_iban(value):
    assert [(f.type, f"it is {value} PLEASE"[f.start:f.end]) for f in find_ids(f"it is {value} PLEASE", {"IBAN"})] == [
        ("IBAN", value)]


@pytest.mark.parametrize("value", ["12345678Z", "12345678-Z", "X1234567L", "RSSMRA85T10A562S", "2 55 08 14 168 025 38"])
def test_european_national_ids(value):
    text = f"it is {value}, ok"
    assert [text[f.start:f.end] for f in find_ids(text, {"NATIONAL_ID"})] == [value]


def test_wrong_check_letter_needs_a_hint():
    assert find_ids("it is 12345678A", {"NATIONAL_ID"}) == []
    assert len(find_ids("mi DNI 12345678A", {"NATIONAL_ID"})) == 1


@pytest.mark.parametrize("value", ["+33 6 12 34 56 78", "+49 1512 3456789", "+1 (415) 555-0132", "+447911123456"])
def test_foreign_phone(value):
    assert found(f"call me: {value}.") == [("PHONE", value)]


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


# Made-up keys, joined here so that secret scanners do not mistake them for real ones.
_BODY = "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


@pytest.mark.parametrize("value", [
    "gsk" + "_" + _BODY, "sk" + "-proj-" + _BODY, "sk" + "-ant-api03-" + _BODY, "ghp" + "_" + _BODY,
    "github" + "_pat_" + _BODY, "AKIA" + "Z7Q2M4N6P8R1T3V5", "AIza" + _BODY[:35], "xoxb" + "-1234567890-" + _BODY,
    "hf" + "_" + _BODY, "rzp" + "_live_" + _BODY[:14], "sk" + "_live_" + _BODY,
    "eyJ" + _BODY + ".eyJ" + _BODY + "." + _BODY,
    "-----BEGIN RSA " + "PRIVATE KEY-----\nMIIabc123+/=\nxyz\n-----END RSA " + "PRIVATE KEY-----",
])
def test_keys_are_masked_without_a_hint(value):
    assert found(f"yeh env me put karde - {value} ok") == [("SECRET", value)]


@pytest.mark.parametrize("text,value", [
    ("my password is Rahul@1234", "Rahul@1234"),
    ("password: hunter2024, thanks", "hunter2024"),
    ("api key = 8f3a9c2e7b1d4f60", "8f3a9c2e7b1d4f60"),
    ("मेरा पासवर्ड Sona#9876 है", "Sona#9876"),
])
def test_passwords_are_masked_when_the_word_is_nearby(text, value):
    assert found(text) == [("SECRET", value)]


@pytest.mark.parametrize("text", [
    "I forgot my password, please reset it", "the password is incorrect", "what is an API key?",
    "use gsk_ at the start", "the sk-learn library", "model gpt-oss-120b is good",
])
def test_talking_about_passwords_is_fine(text):
    assert found(text) == []


def test_other_details_near_the_word_password_keep_their_type():
    assert found("password reset for rahul12@example.com, PAN ABCPE1234F") == [
        ("EMAIL", "rahul12@example.com"), ("PAN", "ABCPE1234F")]


@pytest.mark.parametrize("junk", ["password a1", "-----BEGIN PRIVATE KEY-----", "eyJa.", "a1.", "sk-"])
def test_hostile_secrets_are_quick(junk):
    start = time.perf_counter()
    find_ids(junk * (20_000 // len(junk)))
    assert time.perf_counter() - start < 2


def test_a_number_said_aloud_is_not_labelled_as_a_name():
    from mukhauta.finders import Finding, merge
    phone, name = Finding("PHONE", 10, 40, 0.7, "x"), Finding("NAME", 10, 40, 0.85, "y")
    assert [f.type for f in merge([phone, name])] == ["PHONE"]
    # If the name reaches outside the number, it stays a name, and all of it is covered.
    wider = Finding("NAME", 0, 40, 0.85, "y")
    assert [(f.type, f.start, f.end) for f in merge([phone, wider])] == [("NAME", 0, 40)]


@pytest.mark.parametrize("text, kind, value", [
    ("my passport number is M1234567", "PASSPORT", "M1234567"),
    ("passport_number: KLM445566", "PASSPORT", "KLM445566"),
    ("mera bank account number 50100234567891 hai", "ACCOUNT", "50100234567891"),
    ("a/c no. 012345678901", "ACCOUNT", "012345678901"),
    ("bank_account_number: '0456123789'", "ACCOUNT", "0456123789"),
    ("Your login security code is: 771204", "SECRET", "771204"),
    ("OTP 4821 hai", "SECRET", "4821"),
    ("482913 is your OTP", "SECRET", "482913"),
    ("the secret key is 9x2b7q.", "SECRET", "9x2b7q"),
    ("phone_number: 415-555-0134", "PHONE", "415-555-0134"),
    ("ID_number: 987001234", "NATIONAL_ID", "987001234"),
])
def test_values_that_say_what_they_are(text, kind, value):
    assert found(text) == [(kind, value)]


@pytest.mark.parametrize("text", [
    "pin code 411001", "pin: 411001", "my account shows 3 orders", "order number 482915637204", "the code review is in room 4021",
    "passport office opens at 1000", "security code review 2024", "order id number 98123455", "your account has 500000 points",
])
def test_ordinary_numbers_stay(text):
    assert found(text) == []


@pytest.mark.parametrize("text, expected", [
    ("{'Passport Number': 'KLM445566', 'City': 'Pune'}", [("PASSPORT", "KLM445566")]),
    ('{"bank_account_number": "0456123789"}', [("ACCOUNT", "0456123789")]),
    ("{'Phone Number': '415-555-0134'}", [("PHONE", "415-555-0134")]),
    ("{'ID Number': '987001234'}", [("NATIONAL_ID", "987001234")]),
    ("{'OTP': '482913'}", [("SECRET", "482913")]),
    ("recipient: XX431000000343434343434", [("IBAN", "XX431000000343434343434")]),  # no such country
    ("transfer to iban QQ12 is late", []),
    ("tracking id AB431000000343434343434", []),
])
def test_values_inside_printed_data(text, expected):
    assert found(text) == expected


@pytest.mark.parametrize("text, kind, value", [
    ("My Aadhaar number is XXXX XXXX 1234.", "AADHAAR", "XXXX XXXX 1234"),
    ("aadhaar: ********8038", "AADHAAR", "********8038"),
    ("Aadhaar ****-****-4043 hai", "AADHAAR", "****-****-4043"),
    ("card 512947xxxxxx0276 is blocked", "CARD", "512947xxxxxx0276"),
    ("Card holder, **** **** **** 8015", "CARD", "**** **** **** 8015"),
    ("My account number is XX5260.", "ACCOUNT", "XX5260"),
    ("ending in ******0502, will", "ACCOUNT", "******0502"),
])
def test_half_hidden_numbers(text, kind, value):
    assert [(f.type, text[f.start:f.end]) for f in find_ids(text)] == [(kind, value)]


@pytest.mark.parametrize("text", ["size XXL 2023", "2 x 1234", "5*1234", "**1234 reasons**", "xx", "XXXX", "** 500 off **", "10x1000"])
def test_not_half_hidden_numbers(text):
    assert find_ids(text) == []


@pytest.mark.parametrize("text, value", [
    ("Loan EMI bounce hua, 88819683251 mein balance kam tha", "88819683251"),
    ("खाता नंबर 35054325462920 पर 5000", "35054325462920"),
    ("बैंक खाता संख्या: 1430836535298124", "1430836535298124"),
    ("NEFT to 100392607736647 failed", "100392607736647"),
])
def test_account_near_a_bank_word(text, value):
    assert value in [text[f.start:f.end] for f in find_ids(text)]


@pytest.mark.parametrize("text", ["bank txn ref 984822416353", "NEFT UTR: 98482241635312", "bank order no 55098482241635", "EMI is Rs 123456789", "roll number 80428308612345"])
def test_other_long_numbers_near_a_bank_word(text):
    assert find_ids(text) == []


@pytest.mark.parametrize("text, value", [
    ("OTP aaya tha 139374 lekin app accept na", "139374"),
    ("The OTP for verification is 508565.", "508565"),
    ("आपका ओटीपी 935088 है", "935088"),
])
def test_one_time_code_in_a_sentence(text, value):
    assert [(f.type, text[f.start:f.end]) for f in find_ids(text)] == [("SECRET", value)]


@pytest.mark.parametrize("text", ["OTP nahi aaya, order 139374 ka", "No OTP for Rs 5000", "OTP aaya. 110001 pin code", "otp expired\n202412"])
def test_other_numbers_after_a_code_word(text):
    assert find_ids(text) == []


@pytest.mark.parametrize("text", ["I have my passport, M5060245, and", "K8899917 is my ID", "पास G6204115 और"])
def test_passport_shape(text):
    assert [f.type for f in find_ids(text)] == ["PASSPORT"]


def test_passport_shape_after_order():
    assert find_ids("order no: K8899917") == []


@pytest.mark.parametrize("text", ["unka कार्ड 8267115196965369 swipe", '{"pan":"8248401527296623","exp":"11/30","cvv":"123"}'])
def test_card_with_a_wrong_digit(text):
    assert "CARD" in [f.type for f in find_ids(text)]


def test_phone_inside_an_encoded_link():
    text = "To=%2B917130668445&Body=hi"
    assert [(f.type, text[f.start:f.end]) for f in find_ids(text)] == [("PHONE", "917130668445")]


@pytest.mark.parametrize("text", ["X" * 20000, "*" * 20000, "x-" * 10000, "* " * 10000, "otp " * 5000, "otp" + " a" * 10000, "bank 1" * 4000, "X1" * 10000])
def test_new_patterns_stay_fast(text):
    start = time.perf_counter()
    find_ids(text)
    assert time.perf_counter() - start < 1
