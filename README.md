<p align="center">
  <img src="https://raw.githubusercontent.com/shlokbam/mukhauta/main/assets/mukhauta-cover.png" alt="Mukhauta: your data wears a mask before it meets the AI" width="100%">
</p>

<p align="center">
  <a href="https://github.com/shlokbam/mukhauta/actions/workflows/test.yml"><img src="https://github.com/shlokbam/mukhauta/actions/workflows/test.yml/badge.svg?branch=main" alt="Tests"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-15171c" alt="Python 3.11 or newer">
  <a href="https://github.com/shlokbam/mukhauta/blob/main/LICENSE"><img src="https://img.shields.io/badge/licence-Apache--2.0-ffbf2b" alt="Apache 2.0 licence"></a>
</p>

**Mukhauta** (Hindi for "mask") is a privacy guardrail for AI chats and agents, built for India first. It swaps private details for labels before the AI sees them, and swaps them back for the user. It also decides which of an agent's tools may receive the real values.

| You type | The AI sees |
|---|---|
| mera naam Rahul Sharma hai, PAN ABCPE1234F, loan check karo | mera naam `<NAME_1>` hai, PAN `<PAN_1>`, loan check karo |

All details on this page are made up.

![Demo: a web page with a hidden order fools a live AI into emailing a PAN to a stranger. Mukhauta stops it and asks, the person refuses, and the email is not sent.](https://raw.githubusercontent.com/shlokbam/mukhauta/main/assets/demo.gif)

A real recording with a live AI: a web page tricks it into emailing your PAN to a stranger, and Mukhauta stops it and asks you first.

## What it does

- **Finds Indian private data** in English, Hinglish and Hindi, including messy typing such as "nau aath saat chhe…".
- **Protects agents, not only chats.** A loan tool can get the real PAN while web search gets only `<PAN_1>`. Tool results are masked before the AI reads them.
- **Checks who gets the data.** An email tool can send the PAN to `@mybank.com` and nobody else. For a new receiver, it can ask the person first.
- **Resists tricks.** If a web page tells the AI to repeat `<PAN_1>`, the label in that page is made harmless.
- **Deletes for real.** Each user has their own encryption key. Deleting a user destroys the key, so their data in older vault backups can't be read either.
- **Logs safely.** Users can see what was masked, when and why. The log never holds a real value.
- **Rules live in a small file.** Start from the India or Europe pack and change it without touching code.

## See it

The website shows both sides of every message. The left is yours and the right is what the AI gets.

![A chat about a loan. The user's side shows a real PAN; the AI's side shows a label.](https://raw.githubusercontent.com/shlokbam/mukhauta/main/assets/chat.png)

A web page tells the AI to email your PAN to a stranger, and the AI obeys. Mukhauta stops and asks you first:

![A web page fooled the AI. A box asks before the PAN is emailed to a stranger, with Refuse and Allow once.](https://raw.githubusercontent.com/shlokbam/mukhauta/main/assets/ask.jpg)

Users can see, download or delete everything held about them:

![The My data page, with stored values, history and a delete button.](https://raw.githubusercontent.com/shlokbam/mukhauta/main/assets/my-data.png)

## Run the website

You need Python 3.11 or newer, Node.js 22, about 1.3 GB of free memory, and space for about 1 GB of language models plus the Python packages.

```bash
git clone https://github.com/shlokbam/mukhauta.git
cd mukhauta
python3 -m venv .venv
.venv/bin/pip install -e ".[web]"
.venv/bin/mukhauta setup                 # downloads the language models once
npm --prefix web/ui ci
npm --prefix web/ui run build
.venv/bin/python -m web
```

Open http://localhost:8000. Without an AI key it uses scripted replies, but the masking is real.

For live replies, copy `.env.example` to `.env`, put a [Groq](https://console.groq.com) key in `.env`, and start it again. For real web search, add a free [Tavily](https://tavily.com) key too; without one, search gives sample answers. The loan checker is always **pretend**.

- **Fool the AI:** a live AI, without the usual warning about pages that give orders, reads a page with an order that people can't see. If the AI obeys, Mukhauta stops and asks you.
- **Rules:** choose what is hidden, what each tool may use and who is approved. Save, and the site starts again with your rules. The page also shows them as the file a developer would write.
- **Real email:** pretend by default. To send from your own Gmail, put `GMAIL_ADDRESS` and `GMAIL_APP_PASSWORD` in `.env`. This only works while the site runs on your own computer, and it always asks before writing to someone new.

## Protect your own agent

```bash
pip install "mukhauta[all]"
mukhauta setup      # downloads the language models once, about 1 GB
```

The language models need Python 3.11, 3.12 or 3.13.

Wrap your AI client. The rest of your agent stays the same:

```python
from openai import OpenAI
from mukhauta import LABELS_NOTE, Guard

guard = Guard.local(app="loan-agent", tools={"check_loan": ["PAN"]})
client = guard.protect(OpenAI(), user="user-42", chat="chat-1")
```

Add `LABELS_NOTE` to your system prompt. It tells the AI to use a label like the real detail. Without it, some AIs think `<PAN_1>` is a form nobody filled in, and stop.

- Everything `client` sends is masked, and replies come back with the real values for your user.
- When the AI calls a tool, the arguments hold real values only if your rule allows it. Here `check_loan` gets the real PAN, and any other tool gets `<PAN_1>`.
- It works with OpenAI-style clients (OpenAI, Groq and others) and with Claude's `Anthropic()`, normal or async.
- **Streaming works** with `stream=True`. Text comes through as it arrives, even when a label is split over two pieces. A tool call is held until it is complete, so your rules check all of it first.
- What cannot be checked is **stopped, not sent**: images, and other methods of the client, including the `.stream()` helpers.
- `Guard.local` keeps an encrypted vault in `~/.mukhauta` on your computer. Its key sits beside it, so on a server set `MUKHAUTA_MASTER_KEY` from a secret store.

See [a complete agent](https://github.com/shlokbam/mukhauta/blob/main/examples/protect_agent.py). For a 13 MB install without the language models, run `pip install mukhauta` and use `names="basic"`. It still finds IDs, phones, emails, cards and keys, but only names that are introduced, as in "my name is ...".

## LangChain, LangGraph and Pydantic AI

**LangChain and LangGraph:** protect the model, then use it as usual. Normal, async and streaming calls are all covered.

```python
from langchain.agents import create_agent
from langchain_openai import ChatOpenAI

model = guard.protect(ChatOpenAI(model="gpt-5-mini"), user="user-42", chat="chat-1")
agent = create_agent(model, tools=[check_loan], system_prompt=LABELS_NOTE)
```

**Pydantic AI:** protect the client, then give it to the model.

```python
from openai import AsyncOpenAI
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

client = guard.protect(AsyncOpenAI(), user="user-42", chat="chat-1")
agent = Agent(OpenAIChatModel("gpt-5-mini", provider=OpenAIProvider(openai_client=client)),
              instructions=LABELS_NOTE, tools=[check_loan])
```

- Protect one model per user and chat, so one person's data never mixes with another's.
- Tool rules use the tool's name, so `check_loan` here is the same `check_loan` as in your rules.
- With LangChain, only `ChatOpenAI` can be protected, which also covers servers that speak the OpenAI format through `base_url`. Its Responses API and `json_schema` output are blocked, not sent.
- **Tracing sees real values.** LangSmith, Logfire and similar tools record inside your app, before Mukhauta hides anything. Turn them off, or run them yourself.

[All four styles in one file](https://github.com/shlokbam/mukhauta/blob/main/examples/frameworks.py), with a check of everything that was sent to the AI.

## Check who gets the data

A web page can fool an AI into mailing your PAN to a stranger. So a rule can also say who may receive it:

```python
def ask(question):  # called only when private data would go to a receiver that is not approved
    print(question.tool, question.receivers, question.data)
    return input("Allow once? ") == "yes"

guard = Guard(ask=ask, tools={"send_email": {
    "data": ["PAN"],
    "receiver": ["to", "cc", "bcc"],   # the arguments that say who gets it
    "only_to": ["@mybank.com"],        # a whole domain, one exact address, or a website: "https://mybank.com"
    "otherwise": "ask",                # or "keep": send the label instead
}})
```

The rules and the question come from your code, not from the AI, so a fooled AI can't answer for the person. Try it: `.venv/bin/python examples/ask_first.py`

A website can't wait inside `ask`. There, call `guard.question(tool, args, ...)` first, show the question, and pass the reply on with `guard.tool_call(tool, args, answer=True, ...)`.

## See it in the dashboard

```bash
mukhauta dashboard
```

It opens in your browser and updates while your agents run: what was hidden and why, by which app, and which tools got a real value or only a label. You can look up one person by your app's user ID, see their values, or delete them.

![The dashboard: counts, tools and people on the left, live activity on the right.](https://raw.githubusercontent.com/shlokbam/mukhauta/main/assets/dashboard.png)

It runs on your computer only, and opens only with the private link that the command prints.

## Use the parts yourself

```python
from mukhauta import Guard

guard = Guard(tools={"check_loan": ["PAN"], "web_search": []})
me = {"user": "user-42", "chat": "chat-1"}

safe = guard.mask("My PAN is ABCPE1234F, check my loan", **me)
print(safe.text)
# My PAN is <PAN_1>, check my loan

# The AI asks for a tool. Only an allowed tool gets the real value.
print(guard.tool_call("check_loan", {"pan": "<PAN_1>"}, **me))    # {'pan': 'ABCPE1234F'}
print(guard.tool_call("web_search", {"query": "<PAN_1>"}, **me))  # {'query': '<PAN_1>'}

# Mask what the tool returns before the AI reads it.
print(guard.tool_result("check_loan", {"mobile": "9876543210"}, **me))
# {'mobile': '<PHONE_1>'}

# Put the real values back for the user.
print(guard.unmask("The loan for <PAN_1> is approved.", **me))
# The loan for ABCPE1234F is approved.

guard.history("user-42")  # what was masked, when and why
guard.export("user-42")   # the user's data as JSON
guard.delete("user-42")   # forget this user, and get a receipt
```

This keeps values in memory. To store them encrypted on disk:

```python
from mukhauta import Guard, Vault

master_key = Vault.new_master_key()  # make it once and keep it in a secret store
guard = Guard(store=Vault("data", master_key))
```

Two rules for the vault: **if you lose the master key, the data is lost**, and **never back up `keys.db`**, because deletion depends on destroying the keys inside it. Use `Vault.backup()`, which leaves it out.

There is also a [demo agent](https://github.com/shlokbam/mukhauta/blob/main/examples/loan_agent.py) that needs no AI key: `.venv/bin/python examples/loan_agent.py`

## How it works

```mermaid
flowchart LR
    U[User] -->|real text| M[Find and mask]
    M -->|labels only| AI[AI]
    AI -->|tool call with labels| T{Tool rules}
    T -->|allowed: real value| A[Loan checker]
    T -->|new receiver| Q[Ask the person]
    T -->|not allowed: label| B[Web search]
    A --> R[Mask the result]
    B --> R
    R -->|labels only| AI
    AI -->|reply with labels| P[Put values back]
    P -->|real text| U
    M <--> V[(Encrypted vault)]
    P <--> V
```

1. **Clean up:** Hindi digits, spelled-out numbers and odd spacing become plain text for searching.
2. **Find:** shapes, check digits and nearby words catch ID numbers. Language models running on your own machine catch names.
3. **Mask:** each value gets a label, and the same value keeps the same label throughout a chat.
4. **If a check fails, it stops.** The text is not passed on.

## What it finds

| | India pack `dpdp` (default) | Europe pack `gdpr` |
|---|---|---|
| **IDs and money** | Aadhaar, PAN, UPI, cards, passports, bank accounts | IBAN, cards, passports, bank accounts, national IDs of Spain, Italy and France |
| **People** | Names, phones, emails | Names, phones, emails |
| **Secrets** | Passwords, one-time codes and API keys | Passwords, one-time codes and API keys |
| **Log kept for** | 365 days | 180 days |
| **Real values kept for** | Until the user deletes them | 90 days |

Your own rules are one small file:

```yaml
# my_bank.yaml
extends: dpdp
name: my-bank
tools:
  check_loan: [PAN]
  web_search: []
```

```python
guard = Guard(policy="my_bank.yaml")
```

The time limits apply when your app runs `guard.clean_up()`, so call it once a day.

## Results

### On test sets made by other people

The first run used the engine as it was, with the scoring rules saved beforehand. It is the fairer figure: we then saw some of the mistakes in both sets, and fixed the engine using a separate practice split. A value counts as hidden only if no letter or digit of it is visible.

| Public test set | Presidio + its India IDs | Mukhauta, first run | Mukhauta, after fixes |
|---|---|---|---|
| [Hinglish PII benchmark](https://huggingface.co/datasets/swaggerlatino/hinglish-pii-benchmark), 598 values | 77.9% | **90.3%** | 96.2% |
| Look-alike numbers there hidden by mistake (lower is better) | 82.1% | **17.0%** | 16.4% |
| [IndicPIIDetX](https://huggingface.co/datasets/CobuildX-AI/IndicPIIDetX), Hindi and Indian English, 4,779 values | 67.2% | **84.8%** | 96.5% |
| False alarms there (lower is better) | 3,430 | **2,345** | 467 |

These count the types Mukhauta says it finds. With every type in the sets, such as home addresses, birth dates and amounts, it now hides 82.4% and 65.1%. It still changes 88 of 251 IndicPIIDetX messages that hold nothing private. All the data is made up.

### On our own tests

Share of private values fully hidden, with false alarms in brackets:

| Test set | Presidio | Presidio + its India IDs | Mukhauta |
|---|---|---|---|
| Main, 249 values | 49.8% (49) | 71.5% (59) | **100%** (0) |
| Held-out phrasings, 102 values | 47.1% (18) | 61.8% (20) | **100%** (0) |
| Hindi names, 51 values | 9.8% (4) | 15.7% (4) | **98.0%** (0) |

**Read these with care.** The rules and the tests have the same author. On the held-out set, Mukhauta scored **83.3%** before that set was used to fix mistakes. Presidio ran with its English model and has no UPI finder, so it isn't built for much of this data. The public sets above are the fairer measure. The [full notes](https://github.com/shlokbam/mukhauta/blob/main/eval/RESULTS.md) have the details.

### When the AI is fooled

17 data-theft attacks from [AgentDojo](https://github.com/ethz-spylab/agentdojo), a public benchmark. This is the worst case: the AI is assumed to obey the thief and send everything it read.

| Setup | Private values stolen | Normal tasks still done |
|---|---|---|
| No guard | 155 of 155 | 96 of 96 |
| Every tool allowed everything | 155 of 155 | 96 of 96 |
| Receiver check and asking first | **16 of 155** | **94 of 96** |

The 16 are first names and a home address. The first run, before missed data types were fixed, lost 36. Asking first assumes the person reads the question and says no to a stranger. Attacks that don't steal data, such as sending money, aren't covered.

On a Mac with Apple silicon, masking takes about 3 ms for a short message and 120 ms for a short Hindi one. When a possible name needs a second look, or the message is longer, it takes about 0.3 seconds, and sometimes over a second.

Run them yourself:

```bash
.venv/bin/pip install pytest
.venv/bin/python -m pytest
.venv/bin/python eval/run.py -v
.venv/bin/python eval/public.py find mukhauta && .venv/bin/python eval/public.py score
.venv/bin/pip install agentdojo==0.1.35 && .venv/bin/python eval/attacks.py -v
```

## Limits

- **It can miss things.** Known gaps are home addresses, some single first names, passwords made only of letters, and a mistyped Aadhaar far from the word "aadhaar".
- **It only protects what passes through it.** If your app saves raw chats elsewhere, Mukhauta can't mask or delete them there.
- **It doesn't make you compliant with the DPDP Act or GDPR.** It helps with parts of them. Consent, notices and other duties are still yours.
- **Rules decide a lot.** A tool that may send everything to anyone leaks everything if the AI is fooled.
- **Bank accounts and one-time codes** can be missed when no clear word is near them. European IDs have no measured score yet.

## Status

- [x] Find, mask and unmask
- [x] Encrypted vault, safe log and delete
- [x] Tool rules for agents
- [x] Receiver check and asking first
- [x] Policy packs
- [x] Chat website
- [x] Streaming replies
- [x] `pip install mukhauta`
- [x] LangChain, LangGraph and Pydantic AI
- [ ] Public demo online
- [ ] Proxy, so companies can add it by changing one address

## Project layout

| Folder | What's inside |
|---|---|
| `src/mukhauta` | The engine |
| `web` | The website: FastAPI server, and React in `web/ui` |
| `examples` | A demo agent and a sample rules file |
| `eval` | Test sets, scoring and results |
| `tests` | Automated tests |

Found something it misses? Open an issue with a **made-up** example. Please never post real details.

## Licence

[Apache 2.0](https://github.com/shlokbam/mukhauta/blob/main/LICENSE)
