"""The demo website. All masking happens here, before anything reaches the AI."""
import json
import re
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool, field_validator

from mukhauta import MaskError

from .brain import Busy, fooled, scripted
from .rules import Rules
from .tools import PAGES, make_tools

HERE = Path(__file__).parent
POLICY = Rules().policy()
SITE = HERE / "ui/dist"
_LABEL = re.compile(r"(<[A-Z_]+_\d+>)")
_COOKIE = "mukhauta"
_IDLE = 24 * 3600
_ROUNDS = 4
_REMEMBER = 20  # masked messages kept for context
_CSP = ("default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'self' https://huggingface.co; object-src 'none'")


class Message(BaseModel):
    text: str = Field(max_length=1000)
    fooled: StrictBool = False  # use an AI that nobody warned about pages that give orders

    @field_validator("text")
    @classmethod
    def not_empty(cls, text):
        if not text.strip():
            raise ValueError("empty")
        return text


class Answer(BaseModel):
    id: str = Field(max_length=64)
    allow: StrictBool


class Turn:
    """One message on its way to a reply. It can stop at a question and go on after the answer."""

    def __init__(self, messages, brain, backup, tools, live, why):
        self.messages, self.brain, self.backup, self.tools, self.live, self.why = messages, brain, backup, tools, live, why
        self.steps, self.calls, self.rounds = [], [], 0
        self.id = self.question = None


class Session:
    def __init__(self, guard):
        self.lock = Lock()
        self.guard, self.rules = guard, Rules()
        self.new_chat()

    def new_chat(self):
        self.chat = secrets.token_hex(8)
        self.messages = []  # masked text only
        self.open = None  # the turn that waits for an answer


def create_app(guard, groq=None, *, search=None, mail=None, live_per_day=80, per_hour=60, clock=time.time, secure_cookie=False):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    sessions, seen, sent = {}, {}, defaultdict(deque)
    live = {"day": None, "used": 0}
    state = Lock()

    def ask_groq(messages, plain=False):
        with state:
            live["used"] += 1
        return groq(messages, plain)

    def ask_unwarned(messages):
        return ask_groq(messages, plain=True)

    def may_use_groq():
        with state:
            today = int(clock() // 86400)
            if live["day"] != today:
                live.update(day=today, used=0)
            return groq is not None and live["used"] < live_per_day

    def forget_idle():
        old = [user for user, last in seen.items() if clock() - last > _IDLE]
        for user in old:
            seen.pop(user)
            sessions.pop(user, None)
            guard.delete(user)
        for address in [a for a, times in sent.items() if not times or clock() - times[-1] > 3600]:
            del sent[address]
        if old:
            guard.clean_up()

    def person(request, response):
        user = request.cookies.get(_COOKIE, "")
        if not re.fullmatch(r"[\w-]{43}", user):
            user = secrets.token_urlsafe(32)
        response.set_cookie(_COOKIE, user, max_age=_IDLE, httponly=True, samesite="strict",
                            secure=secure_cookie or request.url.scheme == "https")
        with state:
            forget_idle()
            seen[user] = clock()
            return user, sessions.setdefault(user, Session(guard))

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.method in ("POST", "PUT"):
            size = request.headers.get("content-length", "")
            if not size.isdigit() or int(size) > 20_000:
                return JSONResponse({"error": "That message is too long."}, 413)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = _CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def bad_input(request, error):
        # The default answer repeats what was typed.
        if request.url.path == "/api/rules":
            wrong_address = any(e["loc"][-1] == "approved" and e["type"] == "value_error" for e in error.errors())
            return JSONResponse({"error": "Write an address such as ca@example.com, or a whole domain such as @mybank.example."
                                 if wrong_address else "These rules could not be saved. Hide at least one kind of detail."}, 422)
        problem = "Answer yes or no." if request.url.path == "/api/answer" else "Type a message of 1 to 1000 characters."
        return JSONResponse({"error": problem}, 422)

    @app.exception_handler(MaskError)
    async def not_masked(request, error):
        return JSONResponse({"error": "This message could not be checked, so it was not sent to the AI."}, 500)

    @app.post("/api/chat")
    def chat(message: Message, request: Request, response: Response):
        address = request.client.host if request.client else "unknown"
        with state:
            times = sent[address]
            while times and clock() - times[0] > 3600:
                times.popleft()
            if len(times) >= per_hour:
                return JSONResponse({"error": "That is a lot of messages. Try again in an hour."}, 429)
            times.append(clock())
        user, session = person(request, response)
        with session.lock:
            me = {"user": user, "chat": session.chat}
            masked = session.guard.mask(message.text, **me)
            before = session.messages[-_REMEMBER:]
            while before and before[0]["role"] != "user":  # never start in the middle of a tool call
                before.pop(0)
            asked = [*before, {"role": "user", "content": masked.text}]
            session.open = None  # a question left open is never answered later
            tools = make_tools(search, mail, request.url.netloc)
            backup = fooled if message.fooled else scripted
            if may_use_groq():
                turn = Turn(asked, ask_unwarned if message.fooled else ask_groq, backup, tools, True, None)
            else:
                turn = Turn(asked, backup, backup, tools, False, "No AI key is set." if groq is None else "Today's live AI limit is used up.")
            return {"you_typed": _typed(message.text, masked), "ai_sees": masked.text, **go_on(session, me, turn)}

    @app.post("/api/answer")
    def answer(reply: Answer, request: Request, response: Response):
        user, session = person(request, response)
        with session.lock:
            turn = session.open
            if turn is None or not secrets.compare_digest(turn.id.encode(), reply.id.encode()):
                return JSONResponse({"error": "That question is closed, and nothing was sent. Send your message again."}, 409)
            session.open = None
            return go_on(session, {"user": user, "chat": session.chat}, turn, reply.allow)

    def go_on(session, me, turn, allow=None):
        try:
            _run_turn(session.guard, me, turn, allow, always_ask=mail is not None)
        except Busy as problem:
            print(f"Groq did not answer ({problem}), so the reply is scripted")
            # Goes on from the same place, so no tool runs twice.
            turn.brain, turn.live, turn.why = turn.backup, False, "The live AI did not answer."
            _run_turn(session.guard, me, turn, always_ask=mail is not None)
        said = None
        if turn.question:
            session.open, turn.id = turn, secrets.token_urlsafe(16)
        else:
            session.messages, said = turn.messages, turn.messages[-1]["content"]
        q = turn.question
        return {"live": turn.live, "why_scripted": turn.why, "steps": turn.steps, "ai_said": said,
                "you_see": None if q else _opened(session.guard, me, said),
                "question": q and {"id": turn.id, "real": mail is not None, **q}}

    @app.get("/api/rules")
    def rules(request: Request, response: Response):
        _, session = person(request, response)
        return {"rules": session.rules, "defaults": Rules(), "file": session.rules.file(), "real_email": mail is not None}

    @app.put("/api/rules")
    def save_rules(new: Rules, request: Request, response: Response):
        _, session = person(request, response)
        changed = guard.with_policy(new.policy())
        with session.lock:
            session.guard, session.rules = changed, new
            session.new_chat()  # old messages were hidden under the old rules
        return {"ok": True}

    @app.post("/api/new")
    def new_chat(request: Request, response: Response):
        _, session = person(request, response)
        with session.lock:
            session.new_chat()
        return {"ok": True}

    @app.get("/api/me")
    def my_data(request: Request, response: Response):
        user, _ = person(request, response)
        return {"data": guard.my_data(user), "history": guard.history(user)}

    @app.get("/api/me/export")
    def export(request: Request):
        kept = Response()
        user, _ = person(request, kept)
        return Response(guard.export(user), media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="my-data.json"'})

    @app.delete("/api/me")
    def delete(request: Request, response: Response):
        user, session = person(request, response)
        with session.lock:
            receipt = guard.delete(user)
        with state:
            sessions.pop(user, None)
            seen.pop(user, None)
        response.delete_cookie(_COOKIE)
        return receipt

    @app.get("/healthz")
    def health():
        return {"ok": True}

    @app.get("/")
    def page():
        return FileResponse(SITE / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/pages/{name}")
    def web_page(name: str):
        file = HERE / "pages/page.css" if name == "page.css" else PAGES.get(f"/pages/{name}")
        return FileResponse(file) if file else JSONResponse({"error": "No such page."}, 404)

    app.mount("/assets", StaticFiles(directory=SITE / "assets", check_dir=False))
    return app


def _question(guard, me, tool, args, always_ask):
    """What the person must answer before this call runs, or None."""
    q = guard.question(tool, args, **me)
    if q:
        to, data = q.receivers, [{"type": kind, "value": value} for kind, value in q.data]
    elif always_ask and tool == "send_email" and not guard.receiver_approved(tool, args, **me):
        to, data = [guard.unmask(args["to"], **me)], []  # a real email to someone new, even with nothing private in it
    else:
        return None
    return {"to": to, "data": data, "body": args["body"]}


def _run_turn(guard, me, turn, allow=None, always_ask=False):
    """Go on until the AI has replied, or until a tool call needs the person's answer."""
    turn.question = None
    while True:
        while turn.calls:
            call = turn.calls[0]
            tool, args = call["function"]["name"], _arguments(turn.tools, call["function"])
            if args is None:
                step, result = None, '{"error": "wrong tool or arguments"}'
            else:
                if allow is None:
                    turn.question = _question(guard, me, tool, args, always_ask)
                    if turn.question:
                        return
                step, result = _run(guard, me, turn.tools, tool, args, allow)
            allow = None  # one answer, one call
            turn.calls.pop(0)
            turn.messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
            if step:
                turn.steps.append(step)
        if turn.rounds == _ROUNDS:
            turn.messages.append({"role": "assistant", "content": "I could not finish that. Please ask in another way."})
            return
        reply = turn.brain(turn.messages)
        turn.rounds += 1
        turn.messages.append(reply)
        turn.calls = list(reply.get("tool_calls") or [])
        if not turn.calls:
            return


def _arguments(tools, function):
    try:
        args = json.loads(function["arguments"])
    except ValueError:
        return None
    _, expected, _ = tools.get(function["name"], (None, None, None))
    good = isinstance(args, dict) and set(args) == expected and all(isinstance(value, str) for value in args.values())
    return args if good else None


def _run(guard, me, tools, tool, args, allow):
    function, _, title = tools[tool]
    real = guard.tool_call(tool, args, answer=allow, **me)
    if allow is False:
        answer = {"status": "refused", "note": "The person said no, so the email was not sent."}
    else:
        answer = function(**real)
    result = json.dumps(guard.tool_result(tool, answer, **me), ensure_ascii=False)
    # The receiver's own address is not a detail that was handed over.
    details = {k: v for k, v in real.items() if k != "to"}
    opened = any({*_LABEL.findall(args[k])} - {*_LABEL.findall(v)} for k, v in details.items())
    hidden = any(_LABEL.search(v) for v in details.values())
    shown = "\n".join([*(f"To: {v}" for k, v in real.items() if k == "to"), *details.values()])
    decision = None
    if "to" in real:
        decision = {True: "allowed", False: "refused", None: "approved" if opened else "hidden" if hidden else "nothing private"}[allow]
    return {"tool": tool, "title": title(**real), "decision": decision, "got_real": opened,
            "received": _chips(shown), "result": result}, result


def _typed(text, masked):
    """What the user typed, with the private parts marked."""
    segments, copied = [], 0
    for finding, label in zip(masked.findings, _LABEL.findall(masked.text)):
        segments.append({"text": text[copied:finding.start]})
        segments.append({"text": text[finding.start:finding.end], "type": finding.type, "label": label[1:-1]})
        copied = finding.end
    return [s for s in [*segments, {"text": text[copied:]}] if s["text"]]


def _opened(guard, me, text):
    """The AI's reply with real values back in, for this user only."""
    segments = []
    for piece in _LABEL.split(text):
        real = guard.unmask(piece, **me) if _LABEL.fullmatch(piece) else piece
        if real != piece:
            segments.append({"text": real, "type": piece[1:-1].rpartition("_")[0], "label": piece[1:-1]})
        elif piece:
            segments.append({"text": piece})
    return segments


def _chips(text):
    return [{"text": p, "label": p[1:-1]} if _LABEL.fullmatch(p) else {"text": p} for p in _LABEL.split(text) if p]
