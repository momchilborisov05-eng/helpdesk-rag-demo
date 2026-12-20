"""A stand-in for the Anthropic client. No test ever calls the real API."""

from types import SimpleNamespace as NS


def usage(inp=2000, out=200):
    return NS(input_tokens=inp, output_tokens=out, cache_creation_input_tokens=0, cache_read_input_tokens=0,
              iterations=None)


def text(value, *cites):
    """A text block; each cite is (document_index, start_block, end_block)."""
    return NS(type="text", text=value, citations=[
        NS(type="content_block_location", document_index=d, start_block_index=s, end_block_index=e)
        for d, s, e in cites] or None)


def response(*blocks, stop="end_turn", model="claude-opus-5-5"):
    return NS(content=[NS(type="thinking", thinking=""), *blocks], stop_reason=stop, model=model, usage=usage())


class FakeClient:
    """``script`` is a response, an exception, or a function that gets the request and returns either."""

    def __init__(self, script):
        self.script, self.requests = script, []
        self.beta = NS(messages=NS(create=self._create))

    async def _create(self, **request):
        self.requests.append(request)
        out = self.script(request) if callable(self.script) else self.script
        if hasattr(out, "__await__"):
            out = await out
        if isinstance(out, BaseException):
            raise out
        return out
