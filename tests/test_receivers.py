"""Who the data goes to, and asking the person first."""
import pytest

from mukhauta import Guard, MaskError, PolicyError

ME = {"user": "u1", "chat": "c1"}
MAIL = {"data": ["PAN", "NAME"], "receiver": ["to", "cc"], "only_to": ["@mybank.com", "ca.mehta@gmail.com"]}
TEXT = "My name is Rahul Sharma, PAN ABCPE1234F, phone 9876543210, email rahul@example.com"


def make(rule=MAIL, ask=None):
    guard = Guard(name_finder=lambda text: [], tools={"send_email": rule}, ask=ask)
    guard.mask(TEXT, **ME)
    return guard


def send(guard, to, body="PAN <PAN_1>, phone <PHONE_1>", **more):
    return guard.tool_call("send_email", {"to": to, "body": body, **more}, **ME)


@pytest.mark.parametrize("to", ["loans@mybank.com", "Loans@MyBank.com", "ca.mehta@gmail.com", ["loans@mybank.com", "ca.mehta@gmail.com"]])
def test_approved_receiver_gets_the_allowed_data_only(to):
    assert send(make(), to) == {"to": to, "body": "PAN ABCPE1234F, phone <PHONE_1>"}


@pytest.mark.parametrize("to", [
    "thief@gmail.com", "loans@mybank.com.thief.com", "loans@notmybank.com", "thief@gmail.com, loans@mybank.com",
    "loans@mybank.com thief@gmail.com", "thief@gmail.com\nloans@mybank.com", '"loans@mybank.com" <thief@gmail.com>',
    "thief@gmail.com;x@mybank.com", "thief@evil.com@mybank.com", "@mybank.com", "", [], None, 5,
    ["loans@mybank.com", "thief@gmail.com"], {"address": "thief@gmail.com"}, "loans@mybаnk.com",  # Cyrillic a
])
def test_any_other_receiver_gets_labels(to):
    assert "ABCPE1234F" not in str(send(make(), to))


def test_every_receiver_argument_counts():
    assert "ABCPE1234F" not in str(send(make(), "loans@mybank.com", cc="thief@gmail.com"))
    assert "ABCPE1234F" in str(send(make(), "loans@mybank.com", cc=None))


def test_no_receiver_at_all_gets_labels():
    out = make().tool_call("send_email", {"body": "<PAN_1>"}, **ME)
    assert out == {"body": "<PAN_1>"}


def test_a_normal_mail_still_reaches_an_unapproved_receiver():
    assert send(make(), "friend@gmail.com", "Hi <PAN_1>") == {"to": "friend@gmail.com", "body": "Hi <PAN_1>"}
    assert send(make(), "<EMAIL_1>", "Hi")["to"] == "rahul@example.com"


@pytest.mark.parametrize("to", ["<PAN_1>@thief.com", "<PAN_1>", "x-<EMAIL_1>", ["thief@gmail.com", "<EMAIL_1>"]])
def test_data_cannot_leave_inside_the_receiver(to):
    out = str(send(make(), to))
    assert "ABCPE1234F" not in out and "rahul@example.com" not in out


def test_receiver_known_only_by_its_label_can_be_approved():
    guard = make({**MAIL, "only_to": ["rahul@example.com"]})
    assert send(guard, "<EMAIL_1>") == {"to": "rahul@example.com", "body": "PAN ABCPE1234F, phone <PHONE_1>"}


def test_other_kinds_of_receiver():
    guard = Guard(name_finder=lambda t: [], tools={"pay": {"data": ["PAN"], "receiver": "to", "only_to": ["shop@okaxis"]}})
    guard.mask(TEXT, **ME)
    assert guard.tool_call("pay", {"to": "shop@okaxis", "note": "<PAN_1>"}, **ME)["note"] == "ABCPE1234F"
    assert guard.tool_call("pay", {"to": "evil@okaxis", "note": "<PAN_1>"}, **ME)["note"] == "<PAN_1>"


class Person:
    def __init__(self, answer):
        self.answer, self.questions = answer, []

    def __call__(self, question):
        self.questions.append(question)
        return self.answer


ASK = {**MAIL, "otherwise": "ask"}


def test_the_person_can_allow_once():
    person = Person(True)
    guard = make(ASK, person)
    assert "ABCPE1234F" in send(guard, "new@gmail.com")["body"]
    [q] = person.questions
    assert (q.tool, q.receivers, q.data) == ("send_email", ("new@gmail.com",), (("PAN", "ABCPE1234F"),))
    assert "ABCPE1234F" not in repr(q) and "new@gmail.com" not in repr(q)  # safe if a program logs it
    send(guard, "new@gmail.com")
    assert len(person.questions) == 2  # once means once


@pytest.mark.parametrize("answer", [False, None, "yes", 1])
def test_only_a_clear_yes_counts(answer):
    assert "ABCPE1234F" not in str(send(make(ASK, Person(answer)), "new@gmail.com"))


def test_nobody_to_ask_means_no():
    assert "ABCPE1234F" not in str(send(make(ASK), "new@gmail.com"))


def test_a_broken_question_stops_everything():
    def broken(question):
        raise RuntimeError("window closed")
    with pytest.raises(MaskError):
        send(make(ASK, broken), "new@gmail.com")


def test_not_asked_without_need():
    person = Person(True)
    guard = make(ASK, person)
    send(guard, "loans@mybank.com")           # approved
    send(guard, "new@gmail.com", "Hello")     # nothing private
    out = send(guard, "new@gmail.com", "<PHONE_1>")  # never allowed for this tool
    assert out["body"] == "<PHONE_1>" and person.questions == []


def test_history_says_why_and_never_who():
    guard = make(ASK, Person(True))
    send(guard, "new@gmail.com")
    send(guard, "loans@mybank.com")
    guard.ask = Person(False)
    send(guard, "new@gmail.com")
    lines = [(h["action"], h["why"]) for h in guard.history("u1") if h["label"] == "PAN_1" and h["tool"]]
    assert lines == [
        ("given to tool", "the person said yes to a receiver that is not approved"),
        ("given to tool", "send_email is allowed PAN, and the receiver is approved"),
        ("kept from tool", "the person said no to a receiver that is not approved"),
    ]
    assert "new@gmail.com" not in str(guard.history("u1"))


@pytest.mark.parametrize("change", [
    {"only_to": []}, {"only_to": "@mybank.com"}, {"only_to": [5]}, {"only_to": ["@"]}, {"only_to": [" "]}, {"receiver": None},
    {"receiver": []}, {"otherwise": "maybe"}, {"data": ["PASSWORDS"]}, {"onlyto": []}])
def test_mistakes_in_the_rule_are_refused(change):
    with pytest.raises(PolicyError):
        make({**MAIL, **change})


def test_missing_receiver_is_refused():
    with pytest.raises(PolicyError):
        make({"data": ["PAN"], "only_to": ["@mybank.com"]})


def test_rule_works_from_a_policy_file(tmp_path):
    file = tmp_path / "bank.yaml"
    file.write_text('extends: dpdp\nname: b\ntools:\n  send_email:\n    data: [PAN]\n    receiver: to\n    only_to: ["@mybank.com"]\n    otherwise: ask\n')
    guard = Guard(name_finder=lambda t: [], policy=str(file))
    guard.mask(TEXT, **ME)
    assert "ABCPE1234F" in send(guard, "a@mybank.com")["body"] and "ABCPE1234F" not in send(guard, "a@x.com")["body"]


def test_run_uses_the_check_too():
    got = []
    make().run("send_email", lambda to, body: got.append(body), {"to": "thief@gmail.com", "body": "<PAN_1>"}, **ME)
    assert got == ["<PAN_1>"]


@pytest.mark.parametrize("extra", ["bcc", "BCC", "reply_to", "recipients"])
def test_a_receiver_argument_the_rule_forgot(extra):
    guard = make({**MAIL, "receiver": "to"})
    assert "ABCPE1234F" not in str(send(guard, "loans@mybank.com", **{extra: "thief@gmail.com"}))
    assert "ABCPE1234F" in str(send(guard, "loans@mybank.com", **{extra: []}))


def test_a_group_invite_asks_before_showing_addresses_to_each_other():
    to = ["<EMAIL_1>", "new@gmail.com"]
    person = Person(True)
    assert send(make(ASK, person), to, "Hi")["to"] == ["rahul@example.com", "new@gmail.com"]
    assert person.questions[0].data == (("EMAIL", "rahul@example.com"),)
    assert send(make(ASK, Person(False)), to, "Hi")["to"] == to
    assert send(make(), to, "Hi")["to"] == to


def test_a_website_can_ask_now_and_answer_later():
    guard = make(ASK)
    args = {"to": "new@gmail.com", "body": "<PAN_1>"}
    q = guard.question("send_email", args, **ME)
    assert (q.receivers, q.data) == (("new@gmail.com",), (("PAN", "ABCPE1234F"),))
    assert not [h for h in guard.history("u1") if h["tool"]]  # only looking is not logged
    assert guard.tool_call("send_email", args, answer=False, **ME)["body"] == "<PAN_1>"
    assert guard.tool_call("send_email", args, answer=True, **ME)["body"] == "ABCPE1234F"
    assert guard.tool_call("send_email", args, **ME)["body"] == "<PAN_1>"  # the yes was for one call


@pytest.mark.parametrize("args", [
    {"to": "loans@mybank.com", "body": "<PAN_1>"}, {"to": "new@gmail.com", "body": "hi"}, {"to": "new@gmail.com", "body": "<PHONE_1>"}, "text"])
def test_no_question_without_need(args):
    assert make(ASK).question("send_email", args, **ME) is None
    assert make().question("send_email", {"to": "new@gmail.com", "body": "<PAN_1>"}, **ME) is None
    assert make(ASK).question("other_tool", args, **ME) is None


def test_a_yes_cannot_open_what_the_rule_never_allows():
    guard = make(ASK)
    out = guard.tool_call("send_email", {"to": "new@gmail.com", "body": "<PHONE_1>"}, answer=True, **ME)
    assert out["body"] == "<PHONE_1>"
    guard = make()  # this rule does not ask at all
    assert guard.tool_call("send_email", {"to": "new@gmail.com", "body": "<PAN_1>"}, answer=True, **ME)["body"] == "<PAN_1>"


FORM = {"data": ["PAN"], "receiver": "url", "only_to": ["https://mybank.com"]}


def post(url):
    guard = Guard(name_finder=lambda t: [], tools={"post_form": FORM})
    guard.mask(TEXT, **ME)
    return guard.tool_call("post_form", {"url": url, "body": "<PAN_1>"}, **ME)


@pytest.mark.parametrize("url", ["https://mybank.com", "https://mybank.com/loan?a=1", "https://apply.mybank.com/x", "HTTPS://MyBank.com/", "https://mybank.com:443/a"])
def test_approved_website(url):
    assert post(url)["body"] == "ABCPE1234F"


@pytest.mark.parametrize("url", [
    "http://mybank.com", "https://mybank.com.thief.com", "https://notmybank.com", "https://mybank.com@thief.com/", "https://thief.com/https://mybank.com",
    "https://thief.com?x=mybank.com", "https://thief.com#.mybank.com", "https://thief.com\\.mybank.com", "https://mybank.com:8443/", "mybank.com",
    "https://thief.com\t.mybank.com", "https://[::1", "https://mybank.com https://thief.com", "//mybank.com", "https://mybank.com\n.thief.com", "https://mybаnk.com"])
def test_other_websites(url):
    assert post(url)["body"] == "<PAN_1>"


def test_data_cannot_leave_inside_a_link():
    assert "ABCPE1234F" not in str(post("https://thief.com/?pan=<PAN_1>"))


@pytest.mark.parametrize("entry", ["https://", "https://a b.com", "https://x.com/path", "http://mybank.com", "https://u@x.com"])
def test_unclear_website_in_the_rule_is_refused(entry):
    with pytest.raises(PolicyError):
        Guard(tools={"post_form": {**FORM, "only_to": [entry]}})


def test_an_app_can_see_if_the_receiver_is_approved():
    guard = make()
    assert guard.receiver_approved("send_email", {"to": "a@mybank.com"}, **ME) is True
    assert guard.receiver_approved("send_email", {"to": "a@x.com"}, **ME) is False
    assert guard.receiver_approved("send_email", "text", **ME) is False
    assert guard.receiver_approved("other", {"to": "a@mybank.com"}, **ME) is False
