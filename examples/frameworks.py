"""The same protected agent in four styles, on a real AI. It needs GROQ_API_KEY.

    pip install "mukhauta[all]" langchain langchain-openai langgraph "pydantic-ai-slim[openai]"
    python examples/frameworks.py langchain      # or langgraph, pydantic-ai, plain

The tools are pretend. At the end it checks every request that was sent to the AI.
"""
import asyncio
import json
import os
import sys

import httpx
from openai import AsyncOpenAI, OpenAI

from mukhauta import LABELS_NOTE, Guard

URL, KEY, MODEL = "https://api.groq.com/openai/v1", os.environ["GROQ_API_KEY"], os.environ.get("MODEL", "openai/gpt-oss-20b")
ASK = ("My name is Rahul Sharma and my PAN is ABCPE1234F. Use check_loan to see if my loan is approved, and use "
       "web_search with my PAN to see if it is listed anywhere. Then tell me both results and my registered mobile.")
PRIVATE = ["Rahul", "ABCPE1234F", "9876543210"]

sent, used = [], []
guard = Guard(names=os.environ.get("NAMES", "full"), tools={"check_loan": ["PAN"], "web_search": []})


def check_loan(pan: str) -> str:
    """Check the status of a loan with a PAN."""
    used.append(("check_loan", pan))
    return json.dumps({"status": "approved", "registered_mobile": "9876543210"})


def web_search(query: str) -> str:
    """Search the web."""
    used.append(("web_search", query))
    return "No results."


def record(request):
    sent.append(request.content.decode())


async def record_async(request):
    record(request)


def langchain():
    from langchain.agents import create_agent

    agent = create_agent(langchain_model(), [check_loan, web_search], system_prompt=LABELS_NOTE)
    return agent.invoke({"messages": [("user", ASK)]})["messages"][-1].content


def langchain_model():
    from langchain_openai import ChatOpenAI

    model = ChatOpenAI(model=MODEL, base_url=URL, api_key=KEY, http_client=httpx.Client(event_hooks={"request": [record]}))
    return guard.protect(model, user="rahul")


def langgraph():
    from langgraph.graph import START, MessagesState, StateGraph
    from langgraph.prebuilt import ToolNode, tools_condition

    model = langchain_model().bind_tools([check_loan, web_search])
    graph = StateGraph(MessagesState)
    graph.add_node("think", lambda state: {"messages": [model.invoke([("system", LABELS_NOTE), *state["messages"]])]})
    graph.add_node("tools", ToolNode([check_loan, web_search]))
    graph.add_edge(START, "think")
    graph.add_conditional_edges("think", tools_condition)
    graph.add_edge("tools", "think")
    said = {}
    for piece, _ in graph.compile().stream({"messages": [("user", ASK)]}, stream_mode="messages"):
        if piece.type == "AIMessageChunk":
            said[piece.id] = said.get(piece.id, "") + piece.text
    return list(said.values())[-1]


def pydantic_ai():
    from pydantic_ai import Agent
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    async def go():
        async with httpx.AsyncClient(event_hooks={"request": [record_async]}) as http:
            client = guard.protect(AsyncOpenAI(base_url=URL, api_key=KEY, http_client=http), user="rahul")
            model = OpenAIChatModel(MODEL, provider=OpenAIProvider(openai_client=client))
            return (await Agent(model, instructions=LABELS_NOTE, tools=[check_loan, web_search]).run(ASK)).output

    return asyncio.run(go())


def plain():
    client = guard.protect(OpenAI(base_url=URL, api_key=KEY, http_client=httpx.Client(event_hooks={"request": [record]})), user="rahul")
    tools = [{"type": "function", "function": {"name": f.__name__, "description": f.__doc__, "parameters": {
        "type": "object", "properties": {arg: {"type": "string"}}, "required": [arg]}}}
        for f, arg in ((check_loan, "pan"), (web_search, "query"))]
    messages = [{"role": "system", "content": LABELS_NOTE}, {"role": "user", "content": ASK}]
    for _ in range(6):
        reply = client.chat.completions.create(model=MODEL, messages=messages, tools=tools).choices[0].message
        messages.append(reply)
        if not reply.tool_calls:
            return reply.content
        for call in reply.tool_calls:
            result = {"check_loan": check_loan, "web_search": web_search}[call.function.name](**json.loads(call.function.arguments))
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})


if __name__ == "__main__":
    style = sys.argv[1] if len(sys.argv) > 1 else "plain"
    answer = {"langchain": langchain, "langgraph": langgraph, "pydantic-ai": pydantic_ai, "plain": plain}[style]()
    print("Tools got: ", used)
    print("You read:  ", answer)
    print("Requests:  ", len(sent))
    print("Private values sent to the AI:", [v for v in PRIVATE if any(v in s for s in sent)] or "none")
