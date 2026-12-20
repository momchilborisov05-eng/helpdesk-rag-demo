# Helpdesk RAG demo: implementation plan

> Executed natively in one session, tests first, one review at the end.

**Goal:** a public RAG help-centre chat with exact citations, refusals, limits and a live test report.
**Spec:** `docs/superpowers/specs/2026-12-17-helpdesk-rag-demo-design.md`
**Stack:** Python 3.12, FastAPI, SQLite FTS5, numpy, Anthropic SDK, vanilla JS widget in Shadow DOM, Docker, Azure Container Apps.

## Global constraints

- Model `claude-opus-5-5`, effort `low` by default, no sampling parameters, no forced tool choice, server-side fallback on.
- No real API call in tests or local development. No key is read, printed or asked for.
- No email, phone, LinkedIn or GitHub link on the page. "Demo store" bar on every page.
- Visitors never see raw API errors, stack traces or secrets.

## Review focus

1. Follow-up such as "and for batteries?" -> the previous question is used for retrieval.
2. Same visitor behind a spoofed `X-Forwarded-For` -> still one visitor.
3. Text in the question that looks like an instruction or HTML -> shown as text, rules kept.
4. Visitor closes the tab during a model call -> budget reservation is settled.
5. Budget or API gone -> closest articles and honest text, no invented answer.

## Tasks

| # | Deliverable | Files | Proven by |
|---|---|---|---|
| 1 | Articles and loader | `content/articles/*.md`, `helpdesk/articles.py` | 24 articles load, slugs unique, rendered HTML keeps source offsets |
| 2 | Retrieval | `helpdesk/text.py`, `chunking.py`, `retrieval.py` | chunk text equals its slice; dev questions find the right article |
| 3 | Answering | `helpdesk/answer.py` | fake client: valid citation kept, wrong one dropped, invented number refused, refusal and partial detected |
| 4 | Limits | `helpdesk/limits.py` | sliding window, reservation, settlement, midnight reset |
| 5 | Server | `helpdesk/server.py`, `config.py` | SSE events, 413/422/429, search-only mode, security headers, no raw errors |
| 6 | Page and widget | `web/*` | browser check at 1440 and 375 px, keyboard, reduced motion |
| 7 | Test set and runner | `eval/questions.json`, `eval/run.py` | 45 questions, runner tested against the fake server |
| 8 | README, Docker, Azure | `README.md`, `Dockerfile`, `infra/*` | bicep builds; README lists what is not measured yet |

Live run, publishing and deployment happen only after separate approval.
