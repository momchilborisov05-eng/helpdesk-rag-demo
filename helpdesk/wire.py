"""Reading a request and answering with a problem, the same way for the chat and for the page of the owner."""

from __future__ import annotations

import asyncio

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError
from starlette.requests import ClientDisconnect

from .owner import one_line, plain_answer
from .text import is_other_script

MAX_MESSAGE = 500
MAX_ANSWER = 600
MAX_BODY = 8_192
BODY_SECONDS = 10.0
NOT_STORED = {"cache-control": "no-store"}


def problem(status: int, code: str, message: str, retry_after: int = 0) -> JSONResponse:
    headers = {"retry-after": str(retry_after)} if retry_after else None
    return JSONResponse({"error": code, "message": message, "retry_after": retry_after}, status, headers)


async def read_json(request: Request, model: type[BaseModel], what: str, limit: int) -> BaseModel | JSONResponse:
    """The body as ``model``, or the problem to answer with. Reads no more than it accepts and does not wait long."""
    unreadable = f"The {what} could not be read."
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        return problem(415, "bad_request", unreadable)
    body = b""
    try:
        async with asyncio.timeout(BODY_SECONDS):
            async for chunk in request.stream():
                body += chunk
                if len(body) > MAX_BODY:
                    return problem(413, "too_long", f"Please keep the {what} under {limit} characters.")
    except TimeoutError:
        return problem(408, "too_slow", f"The {what} did not arrive in time. Please send it again.")
    except ClientDisconnect:
        return problem(400, "bad_request", unreadable)
    try:
        return model.model_validate_json(body)
    except ValidationError:
        return problem(400, "bad_request", unreadable)


async def read_owner_answer(request: Request, model: type[BaseModel], why: str) -> BaseModel | JSONResponse:
    """A question with its answer, tidied. ``why`` ends the message to an owner who wrote it in another script."""
    data = await read_json(request, model, "answer", MAX_ANSWER)
    if isinstance(data, JSONResponse):
        return data
    data.question, data.answer = one_line(data.question), plain_answer(data.answer)
    for text, what, limit in (data.question, "question", MAX_MESSAGE), (data.answer, "answer", MAX_ANSWER):
        if not text:
            return problem(400, "empty", f"Please write the {what}.")
        if len(text) > limit:
            return problem(413, "too_long", f"Please keep the {what} under {limit} characters.")
        if is_other_script(text):
            return problem(400, "language", f"Please write the {what} in English. {why}")
    return data
