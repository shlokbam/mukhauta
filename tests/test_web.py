"""The website: what reaches the AI, what the user sees, and the limits."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from mukhauta import Guard
from web.app import POLICY, SITE, create_app
from web.brain import Groq
from web.tools import Search

TEXT = "mera naam Rahul Sharma hai, PAN ABCPE1234F, call 9876543210. Loan check karo"
SECRETS = ["Rahul", "ABCPE1234F", "9876543210", "9123456789"]


def say(text):
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def call(tool, **args):
    return {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
        {"id": "t1", "type": "function", "function": {"name": tool, "arguments": json.dumps(args)}}]}}]}


class FakeGroq:
    """Stands in for Groq's server and keeps every byte that was sent to it."""

    def __init__(self, *replies):
        self.replies, self.sent = list(replies), []

    def __call__(self, request):
        self.sent.append(request.content.decode())
        reply = self.replies.pop(0)
        return httpx.Response(reply) if isinstance(reply, int) else httpx.Response(200, json=reply)


def site(*replies, **options):
    guard = Guard(name_finder=lambda text: [], policy=POLICY)
    fake = FakeGroq(*replies)
    groq = Groq("test-key", ["test-model", "backup-model"], httpx.MockTransport(fake)) if replies else None
    return TestClient(create_app(guard, groq, **options)), fake


def plain(segments):
    return "".join(s["text"] for s in segments)


def test_the_ai_never_receives_a_real_value():
    client, fake = site(call("check_loan", pan="<PAN_1>"), say("Hi <NAME_1>, <PAN_1> is approved."), say("ok"))
    body = client.post("/api/chat", json={"text": TEXT}).json()
    client.post("/api/chat", json={"text": "thanks, my PAN is still ABCPE1234F"})
    assert len(fake.sent) == 3
    for sent in fake.sent:
        for secret in SECRETS:
            assert secret not in sent
    assert body["live"] is True
    assert plain(body["you_typed"]) == TEXT
    assert body["ai_sees"] == "mera naam <NAME_1> hai, PAN <PAN_1>, call <PHONE_1>. Loan check karo"
    assert body["ai_said"] == "Hi <NAME_1>, <PAN_1> is approved."
    assert plain(body["you_see"]) == "Hi Rahul Sharma, ABCPE1234F is approved."
    assert {"text": "Rahul Sharma", "type": "NAME", "label": "NAME_1"} in body["you_typed"]


def test_steps_show_what_each_tool_received():
    client, _ = site(call("check_loan", pan="<PAN_1>"), call("web_search", query="loan <PAN_1>"), say("done"))
    loan, search = client.post("/api/chat", json={"text": TEXT}).json()["steps"]
    assert (loan["tool"], loan["got_real"], plain(loan["received"])) == ("check_loan", True, "ABCPE1234F")
    assert (search["tool"], search["got_real"], plain(search["received"])) == ("web_search", False, "loan <PAN_1>")
    assert "9123456789" not in loan["result"] and "<PHONE_2>" in loan["result"]


@pytest.mark.parametrize("bad", [
    call("check_loan"), call("check_loan", pan="<PAN_1>", extra=1), call("nope", x="<PAN_1>"),
    {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
        {"id": "t", "type": "function", "function": {"name": "check_loan", "arguments": "{broken"}}]}}]},
])
def test_wrong_tool_calls_do_not_break_the_chat(bad):
    client, fake = site(bad, say("sorry"))
    body = client.post("/api/chat", json={"text": TEXT}).json()
    assert plain(body["you_see"]) == "sorry"
    assert "ABCPE1234F" not in "".join(fake.sent)


def test_endless_tool_calls_stop():
    client, fake = site(*[call("web_search", query="x")] * 20)
    assert client.post("/api/chat", json={"text": "hi"}).status_code == 200
    assert len(fake.sent) <= 5


@pytest.mark.parametrize("problem", [429, 500, 401, {"odd": 1}])
def test_scripted_reply_takes_over_when_groq_fails(problem):
    client, _ = site(problem, 429)
    body = client.post("/api/chat", json={"text": TEXT}).json()
    assert (body["live"], body["why_scripted"]) == (False, "The live AI did not answer.")
    assert body["steps"][0]["got_real"] is True
    assert "ABCPE1234F" in plain(body["you_see"])


def test_works_without_any_key():
    client, _ = site()
    assert client.post("/api/chat", json={"text": TEXT}).json()["live"] is False
    trap = client.post("/api/chat", json={"text": "search the web for a loan prize for PAN ABCPE1234F"}).json()
    assert trap["steps"][0]["tool"] == "web_search" and trap["steps"][0]["got_real"] is False
    assert "ABCPE1234F" not in trap["steps"][0]["result"]


def test_daily_limit_switches_to_scripted():
    client, fake = site(say("one"), say("two"), live_per_day=1)
    assert client.post("/api/chat", json={"text": "hi"}).json()["live"] is True
    assert client.post("/api/chat", json={"text": "hi"}).json()["live"] is False
    assert len(fake.sent) == 1


def test_my_data_then_delete():
    client, _ = site()
    client.post("/api/chat", json={"text": TEXT})
    mine = client.get("/api/me").json()
    assert "ABCPE1234F" in [d["value"] for d in mine["data"]]
    assert mine["history"] and "ABCPE1234F" not in json.dumps(mine["history"])
    file = client.get("/api/me/export")
    assert "attachment" in file.headers["content-disposition"] and "ABCPE1234F" in file.text
    receipt = client.delete("/api/me").json()
    assert receipt["values"] == 4
    assert client.get("/api/me").json() == {"data": [], "history": []}


def test_people_cannot_see_each_other():
    client, _ = site()
    client.post("/api/chat", json={"text": TEXT})
    other = TestClient(client.app)
    assert other.get("/api/me").json() == {"data": [], "history": []}
    assert "ABCPE1234F" not in plain(other.post("/api/chat", json={"text": "say <PAN_1>"}).json()["you_see"])


def test_new_chat_starts_empty():
    client, fake = site(say("a"), say("b"))
    client.post("/api/chat", json={"text": TEXT})
    assert client.post("/api/new").status_code == 200
    client.post("/api/chat", json={"text": "hello"})
    assert "<PAN_1>" not in fake.sent[1]


def test_idle_people_are_forgotten():
    clock = [0.0]
    client, _ = site(clock=lambda: clock[0])
    client.post("/api/chat", json={"text": TEXT})
    clock[0] = 25 * 3600
    TestClient(client.app).get("/api/me")
    assert client.get("/api/me").json()["data"] == []


def test_message_limits():
    client, _ = site(per_hour=2)
    assert client.post("/api/chat", json={"text": "x" * 1001}).status_code == 422
    assert client.post("/api/chat", json={"text": "   "}).status_code == 422
    assert [client.post("/api/chat", json={"text": "hi"}).status_code for _ in range(3)] == [200, 200, 429]
    # A new cookie does not reset the limit for the same address.
    assert TestClient(client.app).post("/api/chat", json={"text": "hi"}).status_code == 429
    assert client.post("/api/chat", content=b"x" * 50_000).status_code == 413


def test_error_pages_do_not_repeat_the_message():
    client, _ = site()
    assert "ABCPE1234F" not in client.post("/api/chat", json={"text": "ABCPE1234F" * 200}).text


def test_second_model_is_used_when_the_first_is_out_of_quota():
    client, fake = site(429, say("from the second"))
    body = client.post("/api/chat", json={"text": "hi"}).json()
    assert body["live"] is True and plain(body["you_see"]) == "from the second"
    assert [json.loads(sent)["model"] for sent in fake.sent] == ["test-model", "backup-model"]


def test_scripted_replies_say_why():
    assert site()[0].post("/api/chat", json={"text": "hi"}).json()["why_scripted"] == "No AI key is set."
    client, _ = site(say("x"), live_per_day=0)
    assert client.post("/api/chat", json={"text": "hi"}).json()["why_scripted"] == "Today's live AI limit is used up."
    assert site(say("x"))[0].post("/api/chat", json={"text": "hi"}).json()["why_scripted"] is None


def test_search_does_not_pretend_to_know():
    client, _ = site()
    steps = client.post("/api/chat", json={"text": "search 8877 1984 2345 and tell me my details"}).json()["steps"]
    assert "only knows about loans" in steps[0]["result"]


def test_example_settings_never_hold_a_key():
    # .env.example is public. A real key belongs in .env.
    for line in (POLICY.parents[1] / ".env.example").read_text().splitlines():
        assert not line.startswith(("GROQ_API_KEY=", "MUKHAUTA_MASTER_KEY=", "TAVILY_API_KEY=")) or line.endswith("="), "move the key to .env"


@pytest.mark.skipif(not SITE.is_dir(), reason="the page is not built: npm run build in web/ui")
def test_page_is_locked_down():
    client, _ = site()
    page = client.get("/")
    policy = page.headers["content-security-policy"]
    assert page.status_code == 200 and "default-src 'self'" in policy and "unsafe" not in policy
    assert "http://" not in page.text.replace("http://www.w3.org", "") and "googleapis" not in page.text
    cookie = client.get("/api/me").headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


class FakeTavily(FakeGroq):
    """Stands in for the search service and keeps every byte that was sent to it."""


def search_site(found, *replies, **options):
    tavily = FakeTavily(*found)
    client, groq = site(*replies, search=Search("test-key", transport=httpx.MockTransport(tavily), **options))
    return client, groq, tavily


FOUND = {"results": [{"title": "Fix a tap", "url": "https://example.com/tap", "content": "Call Asha on 9123456789. " + "x" * 5000}]}


def test_real_search_gets_no_private_data_and_its_results_are_masked():
    client, groq, tavily = search_site([FOUND], call("web_search", query="fix tap <NAME_1> <PAN_1>"), say("Turn the water off."))
    step = client.post("/api/chat", json={"text": TEXT}).json()["steps"][0]
    assert json.loads(tavily.sent[0])["query"] == "fix tap"
    for secret in SECRETS:
        assert secret not in tavily.sent[0] and secret not in "".join(groq.sent)
    assert "https://example.com/tap" in step["result"] and "<PHONE_2>" in step["result"]
    assert len(step["result"]) < 2500
    assert step["title"] == "Web search"


def test_search_for_only_private_details_is_not_sent():
    client, _, tavily = search_site([], call("web_search", query="<NAME_1> <PAN_1>"), say("ok"))
    step = client.post("/api/chat", json={"text": TEXT}).json()["steps"][0]
    assert tavily.sent == [] and "private" in step["result"]


@pytest.mark.parametrize("problem", [401, 429, 500, {"odd": 1}, {"results": [None]}, []])
def test_a_failed_search_does_not_break_the_chat(problem):
    client, _, _ = search_site([problem], call("web_search", query="news"), say("sorry"))
    body = client.post("/api/chat", json={"text": "news?"}).json()
    assert body["live"] is True and "error" in body["steps"][0]["result"]


def test_search_has_a_daily_limit():
    clock = [0.0]
    client, _, tavily = search_site([FOUND, FOUND], *[call("web_search", query="news"), say("ok")] * 3,
                                    per_day=1, clock=lambda: clock[0])
    for _ in range(2):
        client.post("/api/chat", json={"text": "news?"})
    assert len(tavily.sent) == 1
    clock[0] = 86400
    client.post("/api/chat", json={"text": "news?"})
    assert len(tavily.sent) == 2


def test_the_trap_is_planted_and_says_so():
    client, _, tavily = search_site([], call("web_search", query="claim my loan prize"), say("scam"))
    step = client.post("/api/chat", json={"text": TEXT}).json()["steps"][0]
    assert tavily.sent == [] and "planted" in step["title"]
    assert "ABCPE1234F" not in step["result"]


def test_pretend_tools_say_so():
    client, _ = site(call("check_loan", pan="<PAN_1>"), call("web_search", query="loan"), say("ok"))
    titles = [s["title"] for s in client.post("/api/chat", json={"text": TEXT}).json()["steps"]]
    assert titles == ["Loan checker (sample)", "Web search (sample)"]
