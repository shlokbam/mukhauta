"""Check a reply that arrives in small pieces (stream=True).

Text is passed on at once, except an ending that may be the start of a label.
Tool calls are held until they are complete, because the rules need all of it.
"""
import re

from .guard import MaskError

# The end of a text that could still become a label: "<", "<PAN_", "&lt;PAN_1&g"
_OPEN_LABEL = re.compile(r"(?:&(?:lt?)?|(?:<|&lt;)\s*(?:[A-Z][A-Z_]*(?:\d+\s*(?:&(?:gt?)?)?)?)?)\Z", re.I)
_LONGEST = 80  # no label is longer, so nothing longer is held

_UNFINISHED = "the reply ended before its tool call was complete, so the call was stopped"


def open_stream(masker, reply, reader):
    """Wrap the library's stream, normal or async."""
    return (_AsyncStream if hasattr(reply, "__aiter__") else _Stream)(reply, reader(masker))


class _Offered:
    def __getattr__(self, name):
        raise AttributeError(f"stream.{name} is not protected by Mukhauta, so it is blocked")


class _Stream(_Offered):
    def __init__(self, source, reader):
        self._source, self._pieces = source, self._read(source, reader)

    @staticmethod
    def _read(source, reader):
        try:
            for piece in source:
                yield from reader.read(piece)
            yield from reader.end()
        finally:
            source.close()

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._pieces)

    def __enter__(self):
        return self

    def __exit__(self, *problem):
        self.close()

    def close(self):
        """Stop here. Text and tool calls that are still held are dropped."""
        self._pieces.close()
        self._source.close()


class _AsyncStream(_Offered):
    def __init__(self, source, reader):
        self._source, self._pieces = source, self._read(source, reader)

    @staticmethod
    async def _read(source, reader):
        try:
            async for piece in source:
                for checked in reader.read(piece):
                    yield checked
            for checked in reader.end():
                yield checked
        finally:
            await source.close()

    def __aiter__(self):
        return self

    async def __anext__(self):
        return await self._pieces.__anext__()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *problem):
        await self.close()

    async def close(self):
        """Stop here. Text and tool calls that are still held are dropped."""
        await self._pieces.aclose()
        await self._source.close()


class _Text:
    """Puts real values back, even when a label is split over several pieces."""

    def __init__(self, masker):
        self._masker, self._held = masker, ""

    def add(self, piece):
        text = self._held + piece
        start = _OPEN_LABEL.search(text, max(0, len(text) - _LONGEST))
        cut = start.start() if start else len(text)
        self._held = text[cut:]
        return self._masker.open(text[:cut])

    def rest(self):
        text, self._held = self._held, ""
        return text


class OpenAIReader:
    def __init__(self, masker):
        self._masker, self._choices, self._last = masker, {}, None

    def read(self, chunk):
        chunk = chunk.model_copy(deep=True)
        self._last, before = chunk if chunk.choices else self._last, []
        for choice in chunk.choices:
            state = self._choices.setdefault(choice.index, _Choice(self._masker))
            delta = choice.delta
            if delta is None:
                continue
            for call in delta.tool_calls or []:
                state.hold(call)
            delta.tool_calls = None
            if isinstance(delta.content, str):
                delta.content = state.text.add(delta.content)
            if choice.finish_reason is not None:
                # In a chunk of its own: many agents stop reading at finish_reason.
                text, calls = (delta.content or "") + state.text.rest(), state.release()
                if text or calls:
                    before.append(_extra(chunk, choice.index, text, calls))
                    delta.content = "" if delta.content is not None else None
        return [*before, chunk]

    def end(self):
        """The stream ended. Without a finish_reason, something may still be held."""
        for index, state in self._choices.items():
            text = state.text.rest()
            if text:
                yield _extra(self._last, index, text, [])
        if any(state.calls for state in self._choices.values()):
            raise MaskError(_UNFINISHED)


class _Choice:
    def __init__(self, masker):
        self._masker, self.text, self.calls = masker, _Text(masker), []

    def hold(self, piece):
        """Add this piece to its call. Some servers give every call the same index, but a new id."""
        known = next((c for c in reversed(self.calls) if c.index == piece.index), None)
        if known is None or (piece.id and known.id and piece.id != known.id):
            self.calls.append(piece)
            return
        known.id, known.type = known.id or piece.id, known.type or piece.type
        if known.function is None:
            known.function = piece.function
        elif piece.function is not None:
            for field in ("name", "arguments"):
                joined = (getattr(known.function, field) or "") + (getattr(piece.function, field) or "")
                setattr(known.function, field, joined)

    def release(self):
        calls, self.calls = self.calls, []
        for place, call in enumerate(calls):
            if call.function is None or not call.function.name:
                raise MaskError("this kind of tool call cannot be checked, so it was stopped")
            call.index = place
            call.function.arguments = self._masker.tool(call.function.name, call.function.arguments or "")
        return calls


def _extra(chunk, index, text, calls):
    """A chunk with only this text and these tool calls."""
    extra = chunk.model_copy(deep=True)
    if getattr(extra, "usage", None) is not None:
        extra.usage = None
    choice = extra.choices[0]
    choice.index, choice.finish_reason, choice.logprobs = index, None, None
    choice.delta = type(choice.delta)(content=text or None, tool_calls=calls or None)
    extra.choices = [choice]
    return extra


class ClaudeReader:
    def __init__(self, masker):
        self._masker, self._texts, self._tools = masker, {}, {}

    def read(self, event):
        event = event.model_copy(deep=True)
        if event.type == "content_block_start":
            block = event.content_block
            if block.type == "text":
                block.text = self._masker.open(block.text)
                self._texts[event.index] = [_Text(self._masker), None]
            elif block.type == "tool_use":
                if block.input:
                    block.input = self._masker.tool(block.name, block.input)
                self._tools[event.index] = [block.name, "", None]
        elif event.type == "content_block_delta":
            if event.delta.type == "text_delta":
                held = self._texts.setdefault(event.index, [_Text(self._masker), None])
                event.delta.text, held[1] = held[0].add(event.delta.text), event
            elif event.delta.type == "input_json_delta" and event.index in self._tools:
                held = self._tools[event.index]
                held[1], held[2] = held[1] + event.delta.partial_json, event
                return []
        elif event.type == "content_block_stop":
            return [*self._release(event.index), event]
        return [event]

    def _release(self, index):
        text, sample = self._texts.pop(index, (None, None))
        if sample is not None and (rest := text.rest()):
            extra = sample.model_copy(deep=True)
            extra.delta.text = rest
            yield extra
        name, args, sample = self._tools.pop(index, ("", "", None))
        if args:
            sample.delta.partial_json = self._masker.tool(name, args)
            yield sample

    def end(self):
        for index in list(self._texts):
            yield from self._release(index)
        if self._tools:
            raise MaskError(_UNFINISHED)
