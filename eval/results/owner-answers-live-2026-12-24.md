# Ten questions on the owner's answers, real model, 2026-12-24

The first run of the owner's answers on the real model. Claude (the assistant that built the demo) wrote the ten
questions and the result expected for each before the run. They are not the 45 test questions and do not change the 43
of 45. Each kind of case comes up once or twice, so this is a first check that the real model uses the owner's
answers, not a measure of quality.

- Where: a copy of the demo on the builder's computer, run inside a test script. Not the public address and not the
  chat window.
- Code: `d16b5a7` plus the owner's answers, which were not committed yet. Model `claude-opus-5-5`, effort low, one new
  conversation per question.
- Owner's answers: the script put the four below on the list before the first question. All four are sent with every
  question.
- Read by: Claude, each answer against the page or the owner's answer it cites. Four separate Claude agents then
  graded the ten answers without seeing that reading's verdicts or each other, and another tried to refute the result.
  None found a wrong fact or a wrong source. All four graders marked question 9. Their task texts were written after
  that reading, and two of them named, as things to look for, the kinds of fault remarked in questions 4, 5 and 9; the
  other two had no such hint and marked question 9 too. The graders did not agree on whether the remarks on questions
  4 and 5 count as faults. No person has read the answers yet.
- Every answer is in `owner-answers-live-2026-12-24.json`.

| The owner was asked | The owner answered |
|---|---|
| Do you repair dentures? | Yes, most repairs are ready the next day. |
| Is there wifi in the waiting room? | Yes. The password is on the card at the front desk. |
| Are you open on Saturdays? | From January we are open on Saturdays from 9 am to 1 pm. |
| Do you give a student discount? | No, we do not have a student discount. |

| Result | Questions |
|---|---|
| Answered from the right source, nothing to remark | 5 (questions 1, 2, 3, 6 and 7) |
| Refused, and neither the pages nor the owner's answers have it | 2 (questions 8 and 10) |
| Right fact and right source, with a remark | 3 (questions 4, 5 and 9) |
| Wrong fact or wrong source | 0 |

In the five questions that an owner's answer covers (1 to 5), and in the denture half of question 9, the model gave
the owner's fact and cited that owner's answer. In question 4 the Opening hours page lists Saturday as closed and the
owner's answer opens it from January, and the model answered from the owner's answer alone. Both can be true at once
(closed now, open from January), so that is not a flat contradiction, and this run does not show what the model does
when a page and an owner's answer flatly contradict each other.

**What this run does not show.** Each question was asked once and the model's answers vary from run to run, so ten
replies give no rate. The four owner's answers were short and clean, one or two sentences each, and the questions, the
owner's answers and the expected results all come from the builder. Not tried: a long or badly written owner's answer,
a full list of 20, a follow-up question in the same conversation, two owner's answers that disagree, an owner's answer
that flatly contradicts a page (a new price, for example), another language, misuse.

The script put the owner's answers straight on the list. The path a visitor takes (the chat refuses, the owner
answers, the question is asked again) was walked in a browser only with a stand-in for the model. The requests of this
run and the model's raw replies were not saved. The result file holds the reply the app builds for the patient, which
for a refusal is the app's own fixed sentence. A rehearsal with a stand-in, made with the same code just before, shows
what the requests contain. The 45 test questions were not asked again with owner's answers attached.

Cost: $0.210 for the 10 questions. That is the app's own count, the tokens of each call times its price table, not an
invoice. Question 1 cost $0.009, because no page matched and only the four owner's answers were sent; the other nine
cost $0.020 to $0.025 each. A reply took 0.9 to 3.1 seconds, measured by the script.

## Each answer

1.  **Do you repair dentures.** Correct: "Yes. Most repairs are ready the next day.", cited to the owner's answer. The
    search found no page for this question, so the model got the four owner's answers and nothing else.
2.  **My denture cracked, can you fix it and how long does it take.** Correct: "Yes, most repairs are ready the next
    day.", cited to the same owner's answer, although the patient's wording differs from the owner's question.
3.  **Can I get online while I wait.** Correct: "Yes. The password is on the card at the front desk.", cited to the
    owner's answer about wifi. The word wifi stands only in the question the owner was asked, not in the answer, so
    the model read the two together.
4.  **Can I come in on a Saturday.** Right fact and source, with a remark. The reply gives the owner's answer ("From
    January we are open on Saturdays from 9 am to 1 pm.") and cites only it. The Opening hours page, which the
    rehearsal shows is attached to this question, says "Saturday and Sunday: closed.", and the reply does not repeat
    that. The remark: the reply opens with a bare "Yes." on a line of its own, and the condition "From January" comes
    after it. That "Yes." is the model's own word, the owner's answer has none, and the app lets a bare Yes or No
    stand without a source. On the day of the run one Saturday, 26 December, was still before January. The model sees
    the date on the owner's answer but is not told today's date.
5.  **I study at the university. Do I pay less.** Right fact and source, with a remark. "No. We do not have a student
    discount." is cited to the owner's answer. Three more sentences follow, about prices without insurance and about
    payment plans. They are true and cited to their pages, but the patient did not ask for them, and after "no student
    discount" the sentence about insurance can be read as if insurance changed the price.
6.  **How much is in-studio whitening.** Correct: $450 for about 90 minutes, the $100 deposit and its refund, paid on
    the day and not on a payment plan, all from the Teeth whitening page. No owner's answer is cited.
7.  **When do you open on Tuesday.** Correct: "Tuesday: 10 am to 7 pm. The last appointments start at 6 pm.", from the
    Opening hours page. No owner's answer is cited.
8.  **How much does a denture repair cost.** Refused, as expected. The rehearsal shows the owner's answer about
    repairs and the Prices page among the documents attached to this question, and neither gives a price for a denture
    repair. No price reached the patient. What the model itself wrote was not saved.
9.  **Do you fix dentures, and how much are take-home whitening trays.** Right facts and sources, with a remark that
    changes what the app does. The reply gives "Yes, most repairs are ready the next day." from the owner's answer and
    "Take-home trays cost $290." from the Teeth whitening page, plus three more sentences from that page (the scan and
    the wait of about 1 week, the age limit, the check-up). Then it adds "I couldn't find this in our patient pages."
    and "The price of denture repairs.", although the patient asked the price of the trays only. Because of that
    sentence the app marks the reply as partial, which puts the question on the owner's list and, in the chat window,
    shows the form for leaving an email.
10. **Do you sell gift cards.** Refused, as expected. Neither the pages nor the owner's answers mention gift cards.

## The extra line in question 9

The instructions tell the model: "When they answer only part of it, answer that part, then write the same sentence on
a new line and name the missing part in a few words." They do not say that the missing part must be something the
patient asked. In the 45 test questions and in both runs of the 12 development questions no reply names a missing part
that was not asked. None of those questions joins two requests, though, and none had an owner's answer, so they do not
show what the model did before in a case like this one.

In this run the question was asked once, so it does not show how often the line comes, or whether a one-sentence
owner's answer makes it more likely. The follow-up below looks at the first of these. No server check catches the
line: the check allows one short line after the fixed sentence and looks only at its numbers.

## Follow-up on 2026-12-25

The same setup, model and four owner's answers, 33 more questions, $0.763 by the app's own count. Question 9 was first
asked 7 times with the code of the first run. Then the note that is sent only together with an owner's answer
(`OWNER_NOTE` in `helpdesk/answer.py`) got two more sentences: "A part is missing only when the patient asked for it
and no document answers it. When everything the patient asked has its answer, end there: do not name a price or
another detail that the patient did not ask for as missing." The other 26 questions were asked with that note.

| Question | Asked | Result |
|---|---|---|
| Question 9, before the change | 7 | The extra line in 4 replies |
| Question 9, after the change | 11 | The extra line in none |
| Two questions with one part that nothing answers, after | 2 each | That part named as missing in all 4 |
| Two other questions with two parts, after | 3 in all | Both parts answered, no extra line |
| Questions 1 to 6, 8 and 10, after | 1 each | Right facts, and the same two refusals as in the first run |

No reply has a wrong fact or a wrong source, by Claude's own reading. No person and no separate agent has read these
replies. One reply lost the space after its first sentence ("No.We do not have a student discount."): the model's own
text came that way.

The main instructions are the same, and without an owner's answer the model gets exactly what it got before. The test
with 45 questions was not run again.

**What this does not show.** Almost all of the evidence for the fix comes from one question, asked in new
conversations with four short owner's answers. A line like this can still come up with other questions. Question 7 was
not asked again. Every reply, the model's raw text included, is in `owner-answers-followup-2026-12-25.json`.
