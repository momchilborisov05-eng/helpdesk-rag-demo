"""The example a new set-up starts from must work as it is written, and the instructions must not drift from it."""

import tomllib
from dataclasses import fields

from helpdesk.business import Business, Mail, load_business
from helpdesk.server import ROOT

EXAMPLE = ROOT / "business.example.toml"
GUIDE = ROOT / "docs" / "client-setup.md"
SECRETS = {"HELPDESK_OWNER_PASSWORD": "only-for-this-test", "HELPDESK_SMTP_PASSWORD": "only-for-this-test"}


def test_the_example_is_accepted_as_it_is(tmp_path):
    (tmp_path / "pages").mkdir()
    (tmp_path / "pages" / "opening-hours.md").write_text("---\ntitle: a\ncategory: b\n---\nc\n", "utf-8")
    copy = tmp_path / "business.toml"
    copy.write_text(EXAMPLE.read_text("utf-8"), "utf-8")
    business = load_business(copy, SECRETS)
    assert business.mail and business.sites and business.address


def test_the_example_shows_every_setting_and_no_secret():
    data = tomllib.loads(EXAMPLE.read_text("utf-8"))
    assert set(data) == {f.name for f in fields(Business)} - {"owner_password"}
    assert set(data["mail"]) == {f.name for f in fields(Mail)} - {"password"}
    assert "password =" not in EXAMPLE.read_text("utf-8")


def test_the_instructions_name_what_has_to_be_set_and_pasted():
    guide = GUIDE.read_text("utf-8")
    for needed in ("HELPDESK_BUSINESS", "HELPDESK_OWNER_PASSWORD", "HELPDESK_SMTP_PASSWORD", "ANTHROPIC_API_KEY",
                   "TRUSTED_PROXY_HOPS", "/embed.js", "/owner", "python -m helpdesk.mail", "script-src", "frame-src"):
        assert needed in guide, needed
    assert "—" not in guide
