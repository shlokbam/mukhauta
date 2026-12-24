"""The same loan agent, built with LangChain, LangGraph, Pydantic AI and plain Python.

The frameworks and the OpenAI library are real. Only the network is replaced.
"""
import asyncio
import json

import httpx
import pytest

from mukhauta import Guard

openai = pytest.importorskip("openai")

ASK = "mera naam Rahul Sharma hai, PAN ABCPE1234F. Loan check karo"
SECRETS = ["Rahul", "ABCPE1234F", "9876543210"]


class Bank:
    """The pretend tools, and what they were given."""

    def __init__(self):
        self.got = []

    def check_loan(self, pan: str) -> str:
        """Check a loan."""
        self.got.append(("check_loan", pan))
        return json.dumps({"status": "approved", "mobile": "9876543210"})

    def web_search(self, query: str) -> str:
        """Search the web."""
        self.got.append(("web_search", query))
        return "nothing found"


class FakeAI:
    """Uses both tools with the label, then answers with labels. Streams when asked to."""

    def __init__(self):
        self.sent = []

    def __call__(self, request):
        body = json.loads(request.content)
        self.sent.append(request.content.decode())
        if body["messages"][-1]["role"] != "tool":
            message = {"role": "assistant", "content": None, "tool_calls": [
                self.call(0, "check_loan", pan="<PAN_1>"), self.call(1, "web_search", query="loan <PAN_1>")]}
        else:
            message = {"role": "assistant", "content": "<NAME_1>, approved. Mobile <PHONE_1>."}
        if body.get("stream"):
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=self.pieces(message))
        return httpx.Response(200, json={"id": "x", "object": "chat.completion", "created": 1, "model": "m", "choices": [
            {"index": 0, "finish_reason": "tool_calls" if "tool_calls" in message else "stop", "message": message}]})

    @staticmethod
    def call(index, name, **args):
        return {"index": index, "id": f"c{index}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}

    @staticmethod
    def pieces(message):
        deltas = [{"role": "assistant", "tool_calls": [c]} for c in message.get("tool_calls", [])]
        text = message["content"] or ""
        deltas += [{"content": text[i:i + 3]} for i in range(0, len(text), 3)]
        ends = [(d, None) for d in deltas] + [({}, "tool_calls" if "tool_calls" in message else "stop")]
        for delta, reason in ends:
            chunk = {"id": "x", "object": "chat.completion.chunk", "created": 1, "model": "m",
                     "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
            yield f"data: {json.dumps(chunk)}\n\n".encode()
        yield b"data: [DONE]\n\n"

    async def answer(self, request):
        reply = self(request)
        return httpx.Response(reply.status_code, headers=reply.headers, content=b"".join(reply.stream))

    def clients(self):
        return (httpx.Client(transport=httpx.MockTransport(self)),
                httpx.AsyncClient(transport=httpx.MockTransport(self.answer)))


@pytest.fixture
def world():
    guard = Guard(names="basic", tools={"check_loan": ["PAN"], "web_search": []})
    ai, bank = FakeAI(), Bank()
    yield guard, ai, bank


def check(ai, bank, answer):
    assert "Rahul Sharma" in answer and "9876543210" in answer
    assert sorted(bank.got) == [("check_loan", "ABCPE1234F"), ("web_search", "loan <PAN_1>")]
    assert len(ai.sent) == 2
    assert not [s for s in SECRETS for sent in ai.sent if s in sent]


def chat_model(guard, ai):
    lc = pytest.importorskip("langchain_openai")
    http, http_async = ai.clients()
    return guard.protect(lc.ChatOpenAI(model="m", api_key="k", http_client=http, http_async_client=http_async), user="u")


def test_langchain_agent(world):
    agents = pytest.importorskip("langchain.agents")
    guard, ai, bank = world
    agent = agents.create_agent(chat_model(guard, ai), [bank.check_loan, bank.web_search])
    answer = agent.invoke({"messages": [("user", ASK)]})
    check(ai, bank, answer["messages"][-1].content)


def test_langchain_agent_async(world):
    agents = pytest.importorskip("langchain.agents")
    guard, ai, bank = world
    agent = agents.create_agent(chat_model(guard, ai), [bank.check_loan, bank.web_search])
    answer = asyncio.run(agent.ainvoke({"messages": [("user", ASK)]}))
    check(ai, bank, answer["messages"][-1].content)


@pytest.mark.parametrize("asynchronous", [False, True])
def test_langchain_streams(world, asynchronous):
    guard, ai, bank = world
    model, seen = chat_model(guard, ai).bind_tools([bank.check_loan, bank.web_search]), []

    async def read():
        return [piece async for piece in model.astream(ASK)]

    for piece in asyncio.run(read()) if asynchronous else model.stream(ASK):
        seen += [(c["name"], json.loads(c["args"])) for c in piece.tool_call_chunks]
    assert seen == [("check_loan", {"pan": "ABCPE1234F"}), ("web_search", {"query": "loan <PAN_1>"})]
    assert '"stream":true' in ai.sent[0] and not [s for s in SECRETS if s in ai.sent[0]]


def test_langchain_cannot_go_around_the_guard(world):
    """Structured output and the Responses API use other parts of the client."""
    pytest.importorskip("langchain_openai")
    from pydantic import BaseModel

    class Person(BaseModel):
        name: str

    guard, ai, _ = world
    model = chat_model(guard, ai)
    for go in (lambda: model.with_structured_output(Person, method="json_schema").invoke(ASK),
               lambda: model.bind(previous_response_id="r").invoke(ASK)):
        with pytest.raises(AttributeError, match="not protected"):
            go()
    assert ai.sent == []


@pytest.mark.parametrize("way", ["invoke", "ainvoke", "stream"])
def test_langgraph_agent(world, way):
    graphs = pytest.importorskip("langgraph.graph")
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.prebuilt import ToolNode, tools_condition

    guard, ai, bank = world
    tools = [bank.check_loan, bank.web_search]
    model = chat_model(guard, ai).bind_tools(tools)

    def think(state):
        return {"messages": [model.invoke(state["messages"])]}

    async def think_async(state):
        return {"messages": [await model.ainvoke(state["messages"])]}

    graph = graphs.StateGraph(graphs.MessagesState)
    graph.add_node("think", think_async if way == "ainvoke" else think)
    graph.add_node("tools", ToolNode(tools))
    graph.add_edge(graphs.START, "think")
    graph.add_conditional_edges("think", tools_condition)
    graph.add_edge("tools", "think")
    app, thread = graph.compile(checkpointer=InMemorySaver()), {"configurable": {"thread_id": "t"}}
    start = {"messages": [("user", ASK)]}
    if way == "stream":
        said = {}
        for piece, _ in app.stream(start, thread, stream_mode="messages"):
            if piece.type == "AIMessageChunk" and isinstance(piece.content, str):
                said[piece.id] = said.get(piece.id, "") + piece.content
        answer = list(said.values())[-1]
        assert '"stream":true' in ai.sent[0]
    else:
        answer = (app.invoke(start, thread) if way == "invoke" else asyncio.run(app.ainvoke(start, thread)))["messages"][-1].content
    check(ai, bank, answer)


@pytest.mark.parametrize("stream", [False, True])
def test_pydantic_ai_agent(world, stream):
    pydantic_ai = pytest.importorskip("pydantic_ai")
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    guard, ai, bank = world
    client = guard.protect(openai.AsyncOpenAI(api_key="k", http_client=ai.clients()[1]), user="u")
    agent = pydantic_ai.Agent(OpenAIChatModel("m", provider=OpenAIProvider(openai_client=client)),
                              tools=[bank.check_loan, bank.web_search])

    async def go():
        if not stream:
            return (await agent.run(ASK)).output
        async with agent.run_stream(ASK) as reply:
            return "".join([piece async for piece in reply.stream_text(delta=True)])

    check(ai, bank, asyncio.run(go()))


@pytest.mark.parametrize("stream", [False, True])
def test_plain_python_agent(world, stream):
    guard, ai, bank = world
    client = guard.protect(openai.OpenAI(api_key="k", http_client=ai.clients()[0]), user="u")
    messages, answer = [{"role": "user", "content": ASK}], ""
    while not answer:
        if stream:
            deltas = [c.choices[0].delta for c in client.chat.completions.create(model="m", messages=messages, stream=True)]
            answer = "".join(d.content or "" for d in deltas)
            calls = [c for d in deltas for c in d.tool_calls or []]
            messages.append({"role": "assistant", "content": None, "tool_calls": [
                {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}} for c in calls]})
        else:
            reply = client.chat.completions.create(model="m", messages=messages).choices[0].message
            messages.append(reply)
            answer, calls = reply.content or "", reply.tool_calls or []
        for call in calls:
            result = getattr(bank, call.function.name)(**json.loads(call.function.arguments))
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
    check(ai, bank, answer)


def test_a_raw_reply_is_opened_too(world):
    guard, ai, bank = world
    client = guard.protect(openai.OpenAI(api_key="k", http_client=ai.clients()[0]), user="u")
    raw = client.chat.completions.with_raw_response.create(model="m", messages=[{"role": "user", "content": ASK}])
    assert raw.status_code == 200 and "content-type" in raw.headers
    assert json.loads(raw.parse().choices[0].message.tool_calls[0].function.arguments) == {"pan": "ABCPE1234F"}
    assert not [s for s in SECRETS if s in ai.sent[0]]
    with pytest.raises(AttributeError, match="not protected"):
        raw.text


def test_the_note_about_labels_reaches_the_ai_unchanged(world):
    from mukhauta import LABELS_NOTE

    guard, ai, _ = world
    client = guard.protect(openai.OpenAI(api_key="k", http_client=ai.clients()[0]), user="u")
    client.chat.completions.create(model="m", messages=[{"role": "system", "content": LABELS_NOTE}, {"role": "user", "content": ASK}])
    assert json.loads(ai.sent[0])["messages"][0]["content"] == LABELS_NOTE
