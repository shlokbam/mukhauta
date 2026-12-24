"""An agent using the real OpenAI and Claude libraries, with only the network replaced."""
import asyncio
import json
import stat

import httpx
import pytest

from mukhauta import Guard, MaskError

openai = pytest.importorskip("openai")
anthropic = pytest.importorskip("anthropic")
httpx2 = pytest.importorskip("httpx2")  # what the Claude library uses

ASK = "mera naam Rahul Sharma hai, PAN ABCPE1234F. Loan check karo"
SECRETS = ["Rahul", "ABCPE1234F", "9876543210"]


class Server:
    def __init__(self, *replies, library=httpx):
        self.replies, self.sent, self.library = list(replies), [], library

    def __call__(self, request):
        self.sent.append(request.content.decode())
        return self.library.Response(200, json=self.replies.pop(0))

    @property
    def last(self):
        return json.loads(self.sent[-1])


def gpt(content=None, tool=None, **args):
    message = {"role": "assistant", "content": content}
    if tool:
        message["tool_calls"] = [{"id": "c1", "type": "function", "function": {"name": tool, "arguments": json.dumps(args)}}]
    return {"id": "x", "object": "chat.completion", "created": 1, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}]}


def claude(*blocks):
    return {"id": "x", "type": "message", "role": "assistant", "model": "m", "content": list(blocks),
            "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}


def make_guard(**options):
    return Guard(names="basic", tools={"check_loan": ["PAN"], "web_search": []}, **options)


def with_openai(*replies, guard=None):
    server, guard = Server(*replies), guard or make_guard()
    http = httpx.Client(transport=httpx.MockTransport(server))
    return guard.protect(openai.OpenAI(api_key="k", http_client=http), user="u"), server, guard


def with_claude(*replies):
    server, guard = Server(*replies, library=httpx2), make_guard()
    http = httpx2.Client(transport=httpx2.MockTransport(server))
    return guard.protect(anthropic.Anthropic(api_key="k", http_client=http), user="u"), server, guard


def assert_no_secrets(server):
    for sent in server.sent:
        assert not [s for s in SECRETS if s in sent]


def test_an_openai_agent_needs_no_other_change():
    client, server, _ = with_openai(gpt(tool="check_loan", pan="<PAN_1>"), gpt("Hi <NAME_1>, <PAN_1> is approved."), gpt("Bye"))
    messages = [{"role": "user", "content": ASK}]
    reply = client.chat.completions.create(model="m", messages=messages).choices[0].message
    assert json.loads(reply.tool_calls[0].function.arguments) == {"pan": "ABCPE1234F"}  # the tool gets the real one

    messages += [reply, {"role": "tool", "tool_call_id": "c1", "content": json.dumps({"mobile": "9876543210"})}]
    reply = client.chat.completions.create(model="m", messages=messages).choices[0].message
    assert reply.content == "Hi Rahul Sharma, ABCPE1234F is approved."
    assert json.loads(server.last["messages"][1]["tool_calls"][0]["function"]["arguments"]) == {"pan": "<PAN_1>"}

    messages += [reply, {"role": "user", "content": "thanks"}]
    client.chat.completions.create(model="m", messages=messages)
    assert server.last["messages"][3]["content"] == "Hi <NAME_1>, <PAN_1> is approved."
    assert_no_secrets(server)


def test_a_claude_agent_needs_no_other_change():
    client, server, _ = with_claude(
        claude({"type": "tool_use", "id": "t1", "name": "check_loan", "input": {"pan": "<PAN_1>"}}),
        claude({"type": "text", "text": "Approved, <NAME_1>."}))
    messages = [{"role": "user", "content": ASK}]
    reply = client.messages.create(model="m", max_tokens=9, system="Customer phone 9876543210", messages=messages)
    assert reply.content[0].input == {"pan": "ABCPE1234F"}
    messages += [{"role": "assistant", "content": reply.content},
                 {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "mobile 9876543210"}]}]
    reply = client.messages.create(model="m", max_tokens=9, messages=messages)
    assert reply.content[0].text == "Approved, Rahul Sharma."
    assert server.last["messages"][1]["content"][0]["input"] == {"pan": "<PAN_1>"}
    assert_no_secrets(server)


def test_a_tool_that_is_not_allowed_gets_labels_and_the_history_stays_right():
    client, server, _ = with_openai(gpt(tool="web_search", query="loan <PAN_1>"), gpt("ok"))
    messages = [{"role": "user", "content": ASK}]
    reply = client.chat.completions.create(model="m", messages=messages).choices[0].message
    assert json.loads(reply.tool_calls[0].function.arguments) == {"query": "loan <PAN_1>"}
    messages += [reply, {"role": "tool", "tool_call_id": "c1", "content": "nothing"}]
    client.chat.completions.create(model="m", messages=messages)
    assert "loan <PAN_1>" in server.last["messages"][1]["tool_calls"][0]["function"]["arguments"]


def test_async_clients_work():
    server, guard = Server(gpt("Hi <NAME_1>")), make_guard()
    http = httpx.AsyncClient(transport=httpx.MockTransport(server))
    client = guard.protect(openai.AsyncOpenAI(api_key="k", http_client=http), user="u")
    reply = asyncio.run(client.chat.completions.create(model="m", messages=[{"role": "user", "content": ASK}]))
    assert reply.choices[0].message.content == "Hi Rahul Sharma"
    assert_no_secrets(server)


def test_what_cannot_be_checked_is_not_sent():
    client, server, _ = with_openai()
    picture = [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]
    with pytest.raises(MaskError, match="image_url"):
        client.chat.completions.create(model="m", messages=[{"role": "user", "content": picture}])
    with pytest.raises(MaskError, match="image_url"):
        client.chat.completions.create(model="m", messages=[{"role": "user", "content": picture}], stream=True)
    for blocked in (lambda: client.responses, lambda: client.embeddings, lambda: client.chat.completions.parse,
                    lambda: client.chat.completions.stream):
        with pytest.raises(AttributeError, match="not protected"):
            blocked()
    assert server.sent == []


def test_a_persons_name_field_is_not_sent():
    client, server, _ = with_openai(gpt("ok"))
    client.chat.completions.create(model="m", messages=[{"role": "user", "name": "Rahul", "content": "hi"}])
    assert_no_secrets(server)


def test_long_chats_are_logged_once():
    client, _, guard = with_openai(gpt("a"), gpt("b"))
    messages = [{"role": "user", "content": ASK}]
    client.chat.completions.create(model="m", messages=messages)
    before = len(guard.history("u"))
    client.chat.completions.create(model="m", messages=[*messages, {"role": "assistant", "content": "a"}, {"role": "user", "content": "ok"}])
    assert len(guard.history("u")) == before


def test_after_delete_old_text_gets_fresh_labels():
    client, server, guard = with_openai(gpt("a"), gpt("Hi <NAME_1>"))
    messages = [{"role": "user", "content": ASK}]
    client.chat.completions.create(model="m", messages=messages)
    guard.delete("u")
    assert client.chat.completions.create(model="m", messages=messages).choices[0].message.content == "Hi Rahul Sharma"
    assert_no_secrets(server)


def test_only_known_clients_are_wrapped():
    with pytest.raises(TypeError):
        make_guard().protect(object(), user="u")


def test_a_hidden_value_stays_hidden_in_the_same_chat():
    guard, me = make_guard(), {"user": "u", "chat": "c"}
    guard.mask("my name is Rahul Sharma", **me)
    assert guard.mask("Rahul Sharma called again", **me).text == "<NAME_1> called again"
    assert guard.mask("Rahul Sharmaji", **me).text == "Rahul Sharmaji"
    assert guard.mask("Rahul Sharma", user="u", chat="other").text == "Rahul Sharma"


def test_our_labels_are_kept_only_in_text_from_the_ai():
    guard, me = make_guard(), {"user": "u", "chat": "c"}
    guard.mask("my PAN is ABCPE1234F", **me)
    assert guard.mask("<PAN_1> and <PAN_7>", **me, from_ai=True).text == "<PAN_1> and <TEXT_1>"
    assert "<PAN_1>" not in guard.mask("<PAN_1>", **me).text
    assert guard.mask_data({"name": "<PAN_1>"}, **me, from_ai=True) == {"name": "<PAN_1>"}


def test_apps_on_one_computer_share_an_encrypted_vault(tmp_path, monkeypatch):
    monkeypatch.setenv("MUKHAUTA_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MUKHAUTA_MASTER_KEY", raising=False)
    first = Guard.local(app="loan-agent", names="basic", tools={"check_loan": ["PAN"]})
    first.mask("my PAN is ABCPE1234F", user="u", chat="c")
    first.tool_call("check_loan", {"pan": "<PAN_1>"}, user="u", chat="c")
    history = Guard.local(app="other", names="basic").history("u")
    assert [(e["app"], e["tool"], e["action"]) for e in history] == [
        ("loan-agent", "", "masked"), ("loan-agent", "check_loan", "given to tool")]
    key = tmp_path / "home/master.key"
    assert stat.S_IMODE(key.stat().st_mode) == 0o600
    assert not [f for f in key.parent.iterdir() if b"ABCPE1234F" in f.read_bytes()]


def test_a_lost_key_is_not_replaced(tmp_path, monkeypatch):
    monkeypatch.setenv("MUKHAUTA_HOME", str(tmp_path))
    monkeypatch.delenv("MUKHAUTA_MASTER_KEY", raising=False)
    Guard.local(app="a", names="basic")
    (tmp_path / "master.key").unlink()
    with pytest.raises(Exception, match="master.key"):
        Guard.local(app="a", names="basic")
    assert not (tmp_path / "master.key").exists()


def test_a_vault_from_before_apps_still_opens(tmp_path):
    import sqlite3

    from mukhauta import Vault
    key = Vault.new_master_key()
    db = sqlite3.connect(tmp_path / "vault.db")
    db.execute("CREATE TABLE log (id INTEGER PRIMARY KEY, time TEXT NOT NULL, ref TEXT NOT NULL, action TEXT NOT NULL,"
               " label TEXT NOT NULL, type TEXT NOT NULL, why TEXT NOT NULL)")
    db.close()
    guard = Guard(names="basic", store=Vault(tmp_path, key), app="a")
    guard.mask("my PAN is ABCPE1234F", user="u", chat="c")
    assert guard.history("u")[0]["app"] == "a"


def test_check_command(capsys, monkeypatch):
    from mukhauta.__main__ import main
    main(["check", "--basic", "my PAN is ABCPE1234F"])
    assert "my PAN is <PAN_1>" in capsys.readouterr().out
