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
from pydantic import BaseModel, Field, field_validator

from mukhauta import MaskError

from .brain import Busy, scripted
from .tools import make_tools

HERE = Path(__file__).parent
POLICY = HERE / "demo.yaml"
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

    @field_validator("text")
    @classmethod
    def not_empty(cls, text):
        if not text.strip():
            raise ValueError("empty")
        return text


class Session:
    def __init__(self):
        self.lock = Lock()
        self.new_chat()

    def new_chat(self):
        self.chat = secrets.token_hex(8)
        self.messages = []  # masked text only


def create_app(guard, groq=None, *, search=None, live_per_day=80, per_hour=60, clock=time.time, secure_cookie=False):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    sessions, seen, sent = {}, {}, defaultdict(deque)
    live = {"day": None, "used": 0}
    state = Lock()
    tools = make_tools(search)

    def ask_groq(messages):
        with state:
            live["used"] += 1
        return groq(messages)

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
            return user, sessions.setdefault(user, Session())

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.method == "POST":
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
        return JSONResponse({"error": "Type a message of 1 to 1000 characters."}, 422)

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
            masked = guard.mask(message.text, **me)
            before = session.messages[-_REMEMBER:]
            while before and before[0]["role"] != "user":  # never start in the middle of a tool call
                before.pop(0)
            asked = [*before, {"role": "user", "content": masked.text}]
            is_live, why = may_use_groq(), None
            try:
                if not is_live:
                    raise Busy("scripted")
                messages, steps = _answer(guard, me, ask_groq, asked, tools)
            except Busy as problem:
                if is_live:
                    print(f"Groq did not answer ({problem}), so the reply is scripted")
                    why = "The live AI did not answer."
                else:
                    why = "No AI key is set." if groq is None else "Today's live AI limit is used up."
                is_live = False
                messages, steps = _answer(guard, me, scripted, asked, tools)
            session.messages = messages
            said = messages[-1]["content"]
            return {"live": is_live, "why_scripted": why, "you_typed": _typed(message.text, masked), "ai_sees": masked.text,
                    "steps": steps, "ai_said": said, "you_see": _opened(guard, me, said)}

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

    app.mount("/assets", StaticFiles(directory=SITE / "assets", check_dir=False))
    return app


def _answer(guard, me, brain, messages, tools):
    """Let the AI reply, running its tool calls through the guard."""
    messages, steps = list(messages), []
    for _ in range(_ROUNDS):
        reply = brain(messages)
        messages.append(reply)
        if not reply.get("tool_calls"):
            return messages, steps
        for call in reply["tool_calls"]:
            step, result = _run(guard, me, tools, call["function"]["name"], call["function"]["arguments"])
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
            if step:
                steps.append(step)
    messages.append({"role": "assistant", "content": "I could not finish that. Please ask in another way."})
    return messages, steps


def _run(guard, me, tools, tool, arguments):
    function, expected, title = tools.get(tool, (None, None, None))
    try:
        args = json.loads(arguments)
    except ValueError:
        args = None
    if function is None or not isinstance(args, dict) or set(args) != expected \
            or not all(isinstance(value, str) for value in args.values()):
        return None, '{"error": "wrong tool or arguments"}'
    real = guard.tool_call(tool, args, **me)
    result = json.dumps(guard.tool_result(tool, function(**real), **me), ensure_ascii=False)
    [(key, asked)], [got] = args.items(), real.values()
    return {"tool": tool, "title": title(got), "asked": asked, "got_real": bool({*_LABEL.findall(asked)} - {*_LABEL.findall(got)}),
            "received": _chips(got), "result": result}, result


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
