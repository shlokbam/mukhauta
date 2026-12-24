"""Put the guard around an AI client, so the agent's own code stays the same."""
import hashlib
import inspect

from .guard import MaskError
from .stream import ClaudeReader, OpenAIReader, open_stream

_KEEP = {"role", "type", "id", "tool_call_id", "tool_use_id", "is_error", "cache_control"}
_REMEMBER = 5000
_ONLY = "only OpenAI-style clients, Claude clients and LangChain's ChatOpenAI can be protected"


def protect(guard, client, user, chat):
    """Wrap an OpenAI-style client (OpenAI, Groq and others), a Claude client or LangChain's ChatOpenAI."""
    if hasattr(client, "root_client") and hasattr(client, "root_async_client"):
        return _langchain(guard, client, user, chat)
    masker = _Masker(guard, user, chat)
    completions = getattr(getattr(client, "chat", None), "completions", None)
    if completions is not None:
        offered = {"create": _guarded(completions.create, masker, _send_openai, _open_openai, OpenAIReader)}
        raw = getattr(completions, "with_raw_response", None)
        if raw is not None:
            offered["with_raw_response"] = _Closed("client.chat.completions.with_raw_response", create=_guarded(
                raw.create, masker, _send_openai, _open_openai, OpenAIReader, raw=True))
        about = {"base_url": client.base_url} if hasattr(client, "base_url") else {}
        if hasattr(client, "with_options"):
            about["with_options"] = lambda **options: protect(guard, client.with_options(**options), user, chat)
        return _Closed("client", chat=_Closed("client.chat", completions=_Closed("client.chat.completions", **offered)), **about)
    messages = getattr(client, "messages", None)
    if messages is not None and hasattr(messages, "create"):
        return _Closed("client", messages=_Closed("client.messages", create=_guarded(
            messages.create, masker, _send_claude, _open_claude, ClaudeReader)))
    raise TypeError(_ONLY)


def _langchain(guard, model, user, chat):
    """A copy of the model that has only protected clients: normal and async, so neither can go around the guard."""
    if model.root_client is None and model.root_async_client is None:
        raise TypeError("protect the ChatOpenAI model itself, made without its own client")
    clients = {}
    for root, used in (("root_client", "client"), ("root_async_client", "async_client")):
        real = getattr(model, root)
        safe = _Closed(root) if real is None else protect(guard, real, user, chat)
        clients[root] = safe
        clients[used] = _Closed(used) if real is None else safe.chat.completions
    return model.model_copy(update=clients)


class _Closed:
    """Offers only what is protected. Anything else would skip the guard."""

    def __init__(self, path, **offered):
        self.__dict__.update(offered, _path=path)

    def __getattr__(self, name):
        raise AttributeError(f"{self._path}.{name} is not protected by Mukhauta, so it is blocked")


def _guarded(create, masker, send, open_whole, reader, raw=False):
    def call(**options):
        def open_one(masker, reply):
            return open_stream(masker, reply, reader) if options.get("stream") else open_whole(masker, reply)

        def open_reply(masker, reply):
            return _raw(reply, lambda: open_one(masker, reply.parse())) if raw else open_one(masker, reply)

        reply = create(**send(masker, options))
        if inspect.isawaitable(reply):
            async def wait():
                return open_reply(masker, await reply)
            return wait()
        return open_reply(masker, reply)

    return call


def _raw(reply, open_it):
    """The library's raw reply, with only what holds no message: the headers, and the checked reply."""
    opened = []

    def parse():
        if not opened:  # once, so nobody is asked twice about the same tool call
            opened.append(open_it())
        return opened[0]

    return _Closed("raw_response", parse=parse, headers=reply.headers, status_code=reply.status_code)


class _Masker:
    def __init__(self, guard, user, chat):
        self._guard, self._me = guard, {"user": user, "chat": chat}

    def data(self, value, from_ai=False):
        if not isinstance(value, str):
            return self._guard.mask_data(value, **self._me, from_ai=from_ai)
        # Agents send the whole chat every time. Old text is not checked or logged again.
        parts = (self._me["user"], self._me["chat"], str(from_ai), value)
        key = hashlib.sha256("\0".join(parts).encode("utf-8", "surrogatepass")).digest()
        seen = self._guard.seen
        masked = seen.get(key)
        if masked is None or not self._guard.knows_labels(masked, **self._me):
            masked = self._guard.mask_data(value, **self._me, from_ai=from_ai)
            if len(seen) >= _REMEMBER:
                seen.clear()
            seen[key] = masked
        return masked

    def open(self, text):
        return self._guard.unmask(text, **self._me) if isinstance(text, str) else text

    def tool(self, name, args):
        return self._guard.tool_call(name, args, **self._me)

    def content(self, content, from_ai):
        """A message's content: text, or a list of parts."""
        if content is None or isinstance(content, str):
            return content and self.data(content, from_ai)
        return [self._part(_plain(part), from_ai) for part in content]

    def _part(self, part, from_ai):
        if isinstance(part, str):
            return self.data(part, from_ai)
        kind = part.get("type")
        if kind in ("thinking", "redacted_thinking"):
            return part  # the AI wrote it from labels, and it is signed
        if kind in ("text", "refusal"):
            return self._rest(part, from_ai)
        if kind == "tool_use":
            return {**part, "input": self.data(part["input"], from_ai)}
        if kind == "tool_result":
            return {**part, "content": self.content(part.get("content") or "", False)}
        raise MaskError(f"only text can be checked, so a message with {kind} was not sent")

    def _rest(self, fields, from_ai):
        return {k: v if k in _KEEP else self.data(v, from_ai) for k, v in fields.items()}

    def message(self, message):
        message = _plain(message)
        from_ai = message.get("role") == "assistant"
        content, calls = message.pop("content", None), message.pop("tool_calls", None)
        name = message.pop("name", None)
        masked = {**self._rest(message, from_ai), "content": self.content(content, from_ai)}
        if name and message.get("role") != "user":  # for a user, this is a person's name
            masked["name"] = name
        if calls:
            masked["tool_calls"] = [self._call(_plain(call)) for call in calls]
        return masked

    def _call(self, call):
        if "function" not in call:
            raise MaskError("this kind of tool call cannot be checked, so it was not sent")
        function = _plain(call["function"])
        return {**call, "function": {**function, "arguments": self.data(function["arguments"], True)}}


def _send_openai(masker, options):
    return {**options, "messages": [masker.message(m) for m in options["messages"]]}


def _open_openai(masker, reply):
    reply = reply.model_copy(deep=True)
    for choice in reply.choices:
        choice.message.content = masker.open(choice.message.content)
        for call in choice.message.tool_calls or []:
            if getattr(call, "function", None):
                call.function.arguments = masker.tool(call.function.name, call.function.arguments)
    return reply


def _send_claude(masker, options):
    sent = {**options, "messages": [masker.message(m) for m in options["messages"]]}
    if isinstance(sent.get("system"), (str, list, tuple)):
        sent["system"] = masker.content(sent["system"], False)
    return sent


def _open_claude(masker, reply):
    reply = reply.model_copy(deep=True)
    for block in reply.content:
        if block.type == "text":
            block.text = masker.open(block.text)
        elif block.type == "tool_use":
            block.input = masker.tool(block.name, block.input)
    return reply


def _plain(item):
    """Libraries return objects, and agents send those back as they are."""
    if hasattr(item, "model_dump"):
        return item.model_dump(exclude_none=True)
    return dict(item) if not isinstance(item, str) else item
