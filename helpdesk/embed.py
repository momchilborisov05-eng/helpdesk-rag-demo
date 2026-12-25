"""The chat on the website of a company: the page shown in a frame, the same page on its own and the script to paste."""

from __future__ import annotations

import html
import json
from pathlib import Path
from string import Template

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, Response

from .business import Business

WEB = Path(__file__).resolve().parent.parent / "web"


def _json(data: dict) -> str:
    """JSON that can stand inside a script element: no text in it can close the element."""
    return json.dumps(data).replace("<", "\\u003c")


def add_embed(app: FastAPI, business: Business, policy: str) -> None:
    """``policy`` is the usual content security policy. Only who may frame the page differs here."""
    page = Template((WEB / "embed.html").read_text(encoding="utf-8"))
    words = {"name": business.name, "button": business.button, "colour": business.colour}
    script = (WEB / "static" / "embed.js").read_text(encoding="utf-8").replace("__SETTINGS__", _json(words))

    def chat_page(embedded: bool, ancestors: str) -> HTMLResponse:
        settings = {**words, "intro": business.intro, "suggestions": business.suggestions, "embedded": embedded}
        csp = policy.replace("frame-ancestors 'none'", f"frame-ancestors {ancestors}")
        return HTMLResponse(page.substitute(title=html.escape(business.name), settings=_json(settings)),
                            headers={"content-security-policy": csp, "cache-control": "no-cache"})

    @app.api_route("/", methods=["GET", "HEAD"])
    async def alone():
        return chat_page(False, "'none'")

    @app.get("/embed")
    async def framed():
        return chat_page(True, " ".join(["'self'", *business.sites]))

    @app.get("/embed.js")
    async def loader():
        return Response(script, media_type="text/javascript",
                        headers={"cross-origin-resource-policy": "cross-origin", "cache-control": "no-cache"})
