"""What a company has besides the chat: the page where its owner answers the open questions, behind a password."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from .book import AnswerBook
from .business import Business, is_email
from .gate import Gate
from .limits import VisitorLimiter
from .wire import NOT_STORED, problem, read_json, read_owner_answer

WEB = Path(__file__).resolve().parent.parent / "web"
COOKIE = "__Host-owner"  # the prefix makes browsers refuse the cookie without https or from another host
LARGEST_ID = 2**63 - 1


class Login(BaseModel):
    password: str


class Chosen(BaseModel):
    id: int = Field(ge=1, le=LARGEST_ID)


class Written(Chosen):
    question: str
    answer: str


class Contact(BaseModel):
    receipt: str
    email: str


def same_site(request: Request) -> bool:
    """Browsers say where a request comes from. A page of another site must not act with the owner's session."""
    site = request.headers.get("sec-fetch-site")
    if site is not None:
        return site == "same-origin"
    origin = request.headers.get("origin")
    return origin is None or urlsplit(origin).netloc == request.headers.get("host")


def add_office(app: FastAPI, business: Business, book: AnswerBook, visitor_of: Callable[[Request], str],
               attempts: VisitorLimiter, mail_state: Callable[[], str] = lambda: "off") -> None:
    gate = Gate(business.owner_password)
    page = (WEB / "owner.html").read_text(encoding="utf-8")

    def refused(request: Request) -> JSONResponse | None:
        if not same_site(request):
            return problem(403, "other_site", "Please use the page of the owner itself.")
        if not gate.knows(request.cookies.get(COOKIE)):
            return problem(401, "signed_out", "Please sign in again.")
        return None

    def done(found: bool) -> JSONResponse:
        if not found:
            return problem(404, "gone", "This question is no longer on the list.")
        return JSONResponse({"ok": True}, headers=NOT_STORED)

    @app.get("/owner", response_class=HTMLResponse)
    async def owner_page():
        return HTMLResponse(page, headers=NOT_STORED)

    @app.post("/api/owner/login")
    async def login(request: Request):
        if not same_site(request):
            return problem(403, "other_site", "Please use the page of the owner itself.")
        wait = attempts.take(visitor_of(request))
        if wait:
            return problem(429, "too_many", "Too many attempts. Please wait before you try again.", wait)
        data = await read_json(request, Login, "password", 200)
        if isinstance(data, JSONResponse):
            return data
        key = gate.enter(data.password)
        if key is None:
            return problem(401, "wrong_password", "This password is not right.")
        response = JSONResponse({"ok": True}, headers=NOT_STORED)
        response.set_cookie(COOKIE, key, max_age=int(gate.seconds), path="/", secure=True, httponly=True,
                            samesite="strict")
        return response

    @app.post("/api/owner/logout")
    async def logout(request: Request):
        if not same_site(request):
            return problem(403, "other_site", "Please use the page of the owner itself.")
        gate.leave(request.cookies.get(COOKIE))
        response = JSONResponse({"ok": True}, headers=NOT_STORED)
        response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
        return response

    @app.get("/api/owner/questions")
    async def questions(request: Request):
        return refused(request) or JSONResponse({"company": business.name, "questions": book.questions(),
                                                 "mail": mail_state()}, headers=NOT_STORED)

    @app.post("/api/owner/publish")
    async def publish(request: Request):
        if no := refused(request):
            return no
        data = await read_owner_answer(request, Written, "The chat works in English only.")
        return data if isinstance(data, JSONResponse) else done(book.publish(data.id, data.question, data.answer))

    async def on_one(request: Request, act: Callable[[int], bool]) -> JSONResponse:
        if no := refused(request):
            return no
        data = await read_json(request, Chosen, "request", 100)
        return data if isinstance(data, JSONResponse) else done(act(data.id))

    @app.post("/api/owner/unpublish")
    async def unpublish(request: Request):
        return await on_one(request, book.unpublish)

    @app.post("/api/owner/delete")
    async def delete(request: Request):
        return await on_one(request, book.delete)

    @app.post("/api/contact")
    async def contact(request: Request):
        """A customer leaves an address for the question they just asked; the receipt came with the answer."""
        data = await read_json(request, Contact, "email address", 254)
        if isinstance(data, JSONResponse):
            return data
        email = data.email.strip()
        if not is_email(email):
            return problem(400, "email", "Please check the email address.")
        if not book.contact(data.receipt, email):
            return problem(404, "gone", "This question can no longer take an address. Please ask it again.")
        return JSONResponse({"ok": True}, headers=NOT_STORED)
