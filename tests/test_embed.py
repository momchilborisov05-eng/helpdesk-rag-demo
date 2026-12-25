"""The chat on the website of a company: the page for the frame, the page on its own and the script to paste."""

import json
import re

import pytest

from helpdesk.config import Settings
from helpdesk.server import create_app

from .shop import TOML, Browser, open_shop, shop

SITES = "https://www.wheelhouse.example https://wheelhouse.example"
NASTY = """</script><b>"Bits" & 'Bobs'"""


def settings_of(html):
    [block] = re.findall(r'<script type="application/json" id="helpdesk-settings">(.*?)</script>', html, re.S)
    assert "<" not in block
    return json.loads(block)


def script_settings(js):
    return json.loads(re.search(r"const SETTINGS = (\{.*\});\n", js)[1])


def nasty_shop(folder):
    toml = TOML.replace('name = "Wheelhouse Cycles"', f"name = {json.dumps(NASTY)}")
    extra = 'intro = "Ask us <anything>"\nbutton = "<Ask>"\ncolour = "#225533"\n'
    return Browser(open_shop(shop(folder, toml, extra)))


@pytest.fixture
def browser(tmp_path):
    return Browser(open_shop(shop(tmp_path)))


@pytest.mark.parametrize("path, ancestors, embedded", [
    ("/embed", f"'self' {SITES}", True),
    ("/", "'none'", False)])
def test_the_page_of_the_chat(browser, path, ancestors, embedded):
    r = browser.send("GET", path)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    [csp] = r.headers.get_list("content-security-policy")
    assert csp.endswith(f"; frame-ancestors {ancestors}")
    assert "default-src 'none'; script-src 'self'; style-src 'self';" in csp and "unsafe" not in csp
    assert "x-frame-options" not in r.headers
    assert r.headers["cache-control"] == "no-cache" and r.headers["x-content-type-options"] == "nosniff"
    assert settings_of(r.text) == {
        "name": "Wheelhouse Cycles",
        "intro": "AI answers from our help pages. Please check anything important with us.",
        "suggestions": ["What does a service cost?"], "button": "Ask a question", "colour": "#1d4e89",
        "embedded": embedded}
    # nothing runs from inside the page, because the policy forbids it
    assert re.findall(r"<script(?![^>]*(?:src=|application/json))", r.text) == []
    assert '<script src="static/widget.js" defer></script>' in r.text


def test_a_company_without_a_website_can_only_frame_its_own_chat(tmp_path):
    toml = re.sub(r"sites = .*\n", "", TOML)
    r = Browser(open_shop(shop(tmp_path, toml))).send("GET", "/embed")
    assert r.headers["content-security-policy"].endswith("; frame-ancestors 'self'")


def test_the_page_on_its_own_answers_a_head_request(browser):
    assert browser.send("HEAD", "/").status_code == 200


@pytest.mark.parametrize("path", ["/embed", "/"])
def test_the_words_of_the_company_cannot_become_markup(tmp_path, path):
    html = nasty_shop(tmp_path).send("GET", path).text
    found = settings_of(html)
    assert (found["name"], found["intro"], found["button"]) == (NASTY, "Ask us <anything>", "<Ask>")
    assert "<title>&lt;/script&gt;&lt;b&gt;&quot;Bits&quot; &amp; &#x27;Bobs&#x27;</title>" in html
    assert "<b>" not in html and html.count("</script>") == 2


def test_the_script_that_a_website_pastes_in(browser):
    r = browser.send("GET", "/embed.js")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/javascript")
    assert r.headers["cross-origin-resource-policy"] == "cross-origin"
    assert r.headers["cache-control"] == "no-cache"
    assert script_settings(r.text) == {"name": "Wheelhouse Cycles", "button": "Ask a question", "colour": "#1d4e89"}
    assert "__SETTINGS__" not in r.text


def test_the_script_escapes_the_words_of_the_company(tmp_path):
    js = nasty_shop(tmp_path).send("GET", "/embed.js").text
    [line] = [line for line in js.splitlines() if "const SETTINGS" in line]
    assert "<" not in line
    assert script_settings(js) == {"name": NASTY, "button": "<Ask>", "colour": "#225533"}


@pytest.mark.parametrize("path", ["/embed", "/embed.js"])
def test_the_demo_has_no_page_or_script_for_other_websites(path):
    assert Browser(create_app(Settings(live=False))).send("GET", path).status_code == 404


def test_the_page_of_the_demo_has_no_settings_for_the_chat():
    r = Browser(create_app(Settings(live=False))).send("GET", "/")
    assert "helpdesk-settings" not in r.text
    assert r.headers["content-security-policy"].endswith("frame-ancestors 'none'")


def test_a_visitor_can_close_a_chat_that_did_not_open(browser):
    """The Close button of the chat is inside the frame. When the frame stays empty, the script has one of its own."""
    loader, chat = (browser.send("GET", path).text for path in ("/embed.js", "/static/widget.js"))
    assert 'postMessage({ helpdesk: "ready" }, "*")' in chat
    assert 'event.data.helpdesk === "ready"' in loader
    assert "The chat did not open. Please try again later." in loader
    assert 'frame.className = "loading"' in loader
