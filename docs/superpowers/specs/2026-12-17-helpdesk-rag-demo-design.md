# Helpdesk RAG demo: design

**Why.** Upwork clients who want a support chatbot ask for a link they can click. The existing projects only have
screenshots and offline numbers. This is a public page where a visitor asks a question and sees either an answer with the
exact source sentence, or a clear refusal.

**Success.** A public address on the real Claude API; a cap on requests and on spend; a report of 45 questions asked through
the real model, with correct, wrong and refused answers; a README that says what was measured and what was not.

**Not in scope.** Accounts, admin screens, real tickets or email, storing visitor data, other languages than English,
a trained embedding model, contact details of any kind.

## Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| Put all 24 articles in the prompt | Simplest, but it is not retrieval and does not scale to a client's help centre | No |
| Hybrid retrieval (BM25 + vectors) and Claude's native citations | A few more parts; the source position comes from the API, not from text the model typed | **Yes** |
| Ask the model for `[1]` markers (as `smart-notes-ai` does) | Works, but points at a passage, not at a sentence | No |
| Managed vector store and a hosted embedding API | Second key, second bill, nothing gained at 24 articles | No |

## The store

Spokewatt, an invented online shop for e-bike parts. Name checked on 2026-12-17: no search results, no `.com` domain.
Every page carries a fixed "Demo store" bar. 24 help articles in `content/articles/*.md`, written for this demo.

## How an answer is made

1. Limits: message length, requests per visitor, daily budget.
2. Retrieval: BM25 (SQLite FTS5) and a hashing embedder with a hand-written e-bike lexicon, fused with RRF, reranked, then
   grouped: the best 5 whole articles go to the model.
3. Gate: no article shares a meaningful word with the question -> refusal without a model call. Deliberately lenient.
   Close misspellings are corrected first. Greetings, questions without a topic and other alphabets get a hint.
4. Claude Opus 5.5 gets the articles as `document` blocks with citations on, one content block per sentence. Article text is
   data, not instructions.
5. Server checks: a citation must name an existing sentence of a sent article; every statement needs a valid citation;
   every number in the answer must occur in a cited article. A number that only the customer wrote is accepted next to one
   from the articles or in a denial. A failed check turns into a refusal.
6. The visitor sees the stages while waiting, then the whole checked answer. Unchecked text is never shown.

Outcomes: `answer`, `partial` (cited answer plus an open part), `refusal`, `search_only` (no key, budget used up or API
error: closest articles, no generated text), `hello`, `language`, `unclear` (a hint, no model call).

## Limits

| Limit | Value | Survives a restart |
|---|---|---|
| Message length | 500 characters | yes |
| Per visitor | 10 a minute, 20 a day, 2 at once | no |
| Model calls at once | 3 | - |
| Daily spend in the app | $1.50, worst case reserved before the call | no |
| Monthly spend in the Claude Console workspace | $10 | yes, this is the hard stop |

## Privacy

The email box after a refusal builds a ticket preview in the browser. The address is never sent to the server. Questions are
not logged; logs hold outcome, timing, token counts and cost. The last turns of a chat stay in memory for 30 minutes, the
network address of a visitor for a day. The browser keeps the last 20 answers until the tab is closed.

## Page

A workshop manual: cool light grey, dark ink, one accent (marker yellow) for buttons and for the highlighted source
sentence. Sofia Sans Extra Condensed for headings, Golos Text for body, served from the page itself. The hero is a drawn
e-bike with numbered parts; each number asks the chat a question. The one special interaction: the cited article opens
beside the chat and the exact sentence is marked.

## Test

45 questions written before the first live run: 32 answerable, 10 not answerable, 3 manipulation attempts. Expected facts and
articles are fixed beforehand. `python -m eval.run` asks them through the public address, checks facts and cited articles,
and writes a report. Verdicts changed after reading the answers are listed with a reason. The home page gets the result from
`/api/results`, which returns numbers only for a run against the real model whose answers have been read. Retrieval is tuned only on a separate set of 12 questions.
