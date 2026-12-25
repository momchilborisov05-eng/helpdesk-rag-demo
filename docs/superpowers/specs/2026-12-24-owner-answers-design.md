# The chat learns from the owner: design

**Why.** A buyer can point a general assistant at a page and get answers. What a practice needs is the part after "I
don't know": the question reaches a person, the person answers it once, and the next customer gets that answer. This is
the reason to buy the chat instead of using a general assistant. Other products have parts of it (Chatbase, Intercom),
so no text may claim that nobody else does.

**What happens.**
1. A customer asks something the pages do not cover. The chat says so, as before.
2. The question goes on a list for the owner.
3. The owner rewords the question if needed (it may hold personal details, and it becomes the title customers see) and
   writes the answer once.
4. The next customer who asks gets that answer, with a source that says it comes from the practice and on what date.

In the public demo the visitor plays both sides. The owner's side opens in the column beside the chat, where patient
pages open, so both sides are visible at once on a wide screen. On a phone it covers the chat, like a patient page.

## Approaches

| Approach | Trades off |
|---|---|
| **The owner answers on a list and the chat uses the answer at once** (picked) | Needs an owner's view and a second kind of source |
| The chat re-checks its answers when a page or price changes | Useful later, but a visitor cannot see it work in one minute |
| Unanswered questions go to an inbox by email | Simple, but the chat still does not know the answer the next time |

## Decisions

- **A list per visitor, in memory.** The server makes the id. It survives "New chat", so the visitor can come back as
  the next customer. It is erased 30 minutes after its last use, and nobody else can read it.
- **The page search does not change.** All answers from the owner, at most 20, are attached next to the pages it finds,
  so a different wording cannot miss them. In a trial, putting the answers into the page search missed 3 of 10 reworded
  questions and pushed one page out of the results. A search among the answers alone missed "Do you have AC?" when the
  answer was titled "Do you have air conditioning?". A practice with hundreds of answers would need a better search.
- **The instructions to the model change only when an owner's answer is attached.** The 45-question test therefore
  still describes the chat without added answers.
- **An answer from the owner wins over a page** when they disagree, because it is newer.
- **Limits.** 20 questions on a list, 500 characters a question, 600 an answer, 500 lists at a time. English only, like
  the chat. Writing an answer does not call the model.
- **The log** still holds no question and no answer.

## Not in this demo, needed for a client

A login for the owner, storage that survives a restart, a notice to visitors that unanswered questions are kept, and a
way to delete an answer.

## Not verified by the tests

The tests use a stand-in for the model. One paid run on 2026-12-24 asked ten questions on the real model
(`eval/results/owner-answers-live-2026-12-24.md`). The model used and cited the owner's answer in all six questions that
one covers (1 to 5 and the denture half of 9). In the Saturday question the page says closed and the owner's answer says
open from January, and the model answered from the owner's answer alone. Both can be true at once, so the rule that the
owner's answer wins over a page is still untested on the real model. A question with two parts got a "not found" line
for a price nobody asked about, which marks the reply partial and puts the question on the owner's list. The
instructions ask for that line only when the pages "answer only part of" the question, and they have no explicit ban on
naming something the patient did not ask. On 2026-12-25 the line came back in 4 of 7 repeats, so `OWNER_NOTE` now has
that ban. After it the line came in none of 11 repeats, and a part that really is missing was still named in 4 of 4
replies. The model is not told today's date, so it cannot tell whether January has come; in the first run it repeated
"From January" as the owner wrote it.

Not tried on the real model: longer answers, a full list of 20, follow-up questions in the same conversation, two
owner's answers that disagree, an owner's answer that flatly contradicts a page, and the path through the chat window.
