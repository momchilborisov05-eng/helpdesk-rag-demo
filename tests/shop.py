"""A made-up client for the tests: a bicycle workshop with its own pages, a password and a file for its answers."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import httpx2

from helpdesk.business import load_business
from helpdesk.config import Settings
from helpdesk.evidence import NOT_IN_PAGES
from helpdesk.server import create_app

from .fakes import FakeClient, response, text
from .test_server import events

PASSWORD = "seven-green-bicycles"
CHILD_SEAT = "Do you fit child seats?"
YES = "Yes, we fit child seats for 15 euros."

TOML = """
name = "Wheelhouse Cycles"
about = "a bicycle shop and repair workshop"
articles = "pages"
data = "data"
sites = ["https://www.wheelhouse.example", "https://wheelhouse.example"]
suggestions = ["What does a service cost?"]
"""
PAGES = {
    "service.md": ("What a service costs", "Repairs", "A basic service costs 45 euros. It takes two working days."),
    "opening-hours.md": ("Opening hours", "Visits", "We are open from Tuesday to Saturday, 10:00 to 18:00."),
}


def write_shop(folder, toml=TOML, extra=""):
    (folder / "pages").mkdir(exist_ok=True)
    for name, (title, category, body) in PAGES.items():
        (folder / "pages" / name).write_text(f"---\ntitle: {title}\ncategory: {category}\n---\n{body}\n", "utf-8")
    path = folder / "business.toml"
    path.write_text(toml + extra, encoding="utf-8")
    return path


def shop(folder, toml=TOML, extra="", **secrets):
    return load_business(write_shop(folder, toml, extra), {"HELPDESK_OWNER_PASSWORD": PASSWORD, **secrets})


def by_the_documents(request):
    """A stand-in model: it cites the owner's answer when that is attached, or says it found nothing."""
    documents = [b for b in request["messages"][-1]["content"] if b["type"] == "document"]
    for i, d in enumerate(documents):
        if d.get("context") and d["title"] == CHILD_SEAT:
            return response(text(d["source"]["content"][0]["text"], (i, 0, 1)))
    return response(text(NOT_IN_PAGES))


def open_shop(business, **settings):
    base = Settings(live=False, per_minute=1000, per_day=1000)
    return create_app(replace(base, business=business, **settings), client=FakeClient(by_the_documents))


class Browser:
    """One browser with its own cookies, talking to the app over https."""

    def __init__(self, app):
        self.app, self.cookies, self.conversation = app, httpx2.Cookies(), None

    def send(self, method, path, **kw):
        async def go():
            transport = httpx2.ASGITransport(app=self.app)
            async with httpx2.AsyncClient(transport=transport, base_url="https://chat.test",
                                          cookies=self.cookies) as c:
                r = await c.request(method, path, **kw)
                self.cookies = c.cookies
                return r
        return asyncio.run(go())

    def ask(self, message):
        r = self.send("POST", "/api/chat", json={"message": message, "conversation": self.conversation})
        last = events(r.text)[-1][1]
        self.conversation = last["conversation"]
        return last

    def sign_in(self, password=PASSWORD):
        return self.send("POST", "/api/owner/login", json={"password": password})

    def list(self):
        return self.send("GET", "/api/owner/questions").json()["questions"]

    def do(self, action, **data):
        return self.send("POST", f"/api/owner/{action}", json=data)
