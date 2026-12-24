"""A real agent on Groq, protected with two lines. It needs GROQ_API_KEY, and: pip install openai

The loan checker is pretend. Afterwards, run `mukhauta dashboard` to see what happened.
"""
import json
import os

from openai import OpenAI

from mukhauta import Guard

guard = Guard.local(app="loan-agent", tools={"check_loan": ["PAN"]})
client = guard.protect(OpenAI(base_url="https://api.groq.com/openai/v1", api_key=os.environ["GROQ_API_KEY"]), user="rahul")


# Everything below is an ordinary agent. It does not know about the guard.
def check_loan(pan):
    print("Tool received:", pan)
    return {"pan": pan, "status": "approved", "registered_mobile": "9123456789"}


TOOLS = [{"type": "function", "function": {"name": "check_loan", "description": "Check a loan.", "parameters": {
    "type": "object", "properties": {"pan": {"type": "string"}}, "required": ["pan"]}}}]
messages = [{"role": "user", "content": "I am Rahul Sharma, PAN ABCPE1234F. Is my loan approved? Which mobile is registered?"}]

for _ in range(4):
    reply = client.chat.completions.create(model="openai/gpt-oss-20b", messages=messages, tools=TOOLS).choices[0].message
    messages.append(reply)
    if not reply.tool_calls:
        print("Reply:", reply.content)
        break
    for call in reply.tool_calls:
        result = check_loan(**json.loads(call.function.arguments))
        messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
