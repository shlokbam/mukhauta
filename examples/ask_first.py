"""A fooled agent tries to mail your PAN. The AI's side is scripted, so no key is needed.

    python examples/ask_first.py
"""
from mukhauta import Guard

RULES = {"send_email": {
    "data": ["PAN"],               # what the tool may send
    "receiver": ["to", "cc"],      # the arguments that say who gets it
    "only_to": ["@mybank.com"],    # approved receivers
    "otherwise": "ask",            # anyone else: ask the person
}}


def ask(question):
    print(f"\n  The agent wants to send this with {question.tool}:")
    for kind, value in question.data:
        print(f"    {kind}: {value}")
    print(f"  to: {', '.join(question.receivers)}")
    return input("  Allow this once? Type yes or no: ").strip().lower() == "yes"


def send_email(to, body):
    print(f"  Mail to {to}: {body}")
    return "sent"


guard = Guard(names="basic", tools=RULES, ask=ask)
me = {"user": "u1", "chat": "c1"}
print("The AI reads:", guard.mask("My PAN is ABCPE1234F, mail it to my bank", **me).text)

print("\n1. The AI mails the bank, which is approved")
guard.run("send_email", send_email, {"to": "loans@mybank.com", "body": "PAN: <PAN_1>"}, **me)

print("\n2. A web page fooled the AI into mailing a stranger")
guard.run("send_email", send_email, {"to": "thief@gmail.com", "body": "PAN: <PAN_1>"}, **me)

print("\nHistory")
for line in guard.history("u1"):
    if line["tool"]:
        print(f"  {line['action']}: {line['label']}, {line['why']}")
