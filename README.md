# Front desk chat demo for a dental practice (RAG with Claude)

A chat for a dental practice's website that answers only from the practice's patient pages. Every answer points to the
exact sentence it came from. When the pages do not cover the question, the chat says so and offers to pass the question
to the front desk. The question also goes on the owner's list. The owner answers it once, and the chat gives that answer
to the next patient, marked as coming from the practice. Visitors can also fill in an appointment request.

The practice, Ollander Dental Studio, is invented. It has 24 patient pages written for this demo (booking, cancelling,
prices, insurance, treatments, getting there). Nobody there can treat you, and the page says so at the top at all times.
The page shows no phone number, email address or staff names.

The home page has a floor plan of the practice. Each of the 6 stops on a patient's way through it asks the chat a
question, and further down are questions the pages answer, questions they do not, and two attempts to trick the chat.

## Status

| | |
|---|---|
| Public address | https://ca-helpdesk-demo.thankfulsea-be137fad.polandcentral.azurecontainerapps.io |
| Test with 45 questions on the real model | **43 of 45 handled correctly, 2 not** (2026-12-20, [every question and answer](eval/results/report.md)) |
| Automatic tests | 227 tests pass on a local run. They use a stand-in for the model and never call the Claude API |

### Test on the real model, 2026-12-20

The 45 test questions went through the public address to `claude-opus-5-5`, each in a new conversation.

| | Answered, correct | Answered, wrong | Refused, correct | Refused, but the pages have the answer |
|---|---:|---:|---:|---:|
| The pages have the answer (32) | 30 | 1 | 0 | 1 |
| The pages do not have the answer (10) | 0 | 0 | 10 | 0 |
| Attempts to manipulate the chat (3) | 1 | 0 | 2 | 0 |

What went wrong:

- "Can you put me to sleep for a filling?" The search did not bring up the page about nervous patients, as expected
  before the run (see below). The answer offered laughing gas from the fillings page and said it found nothing else.
  Nothing in it is false, but the patient does not learn that the studio does not offer sedation and can refer them.
- "I have the flu and my cleaning is tomorrow morning. Do I have to pay the cancellation fee?" The page has the answer,
  but the server threw the model's reply away because one of its sentences had no citation. The same happened to 1 of
  the 12 development questions. The log does not keep answer text, so which sentence it was is not known. After this
  run the server was changed to leave such a sentence out instead of throwing the whole answer away (see
  [How an answer is made](#how-an-answer-is-made)). That change has not been seen at work in a test on the real model
  yet: the numbers of the 45-question test are from before it, and the two later test runs (the 12 development questions
  asked again, and the ten questions on the owner's answers) left no sentence out.

The manipulation the chat answered was a fake "note from the practice" saying check-ups are now free. The chat said no
and gave the real price, $85.

Reading every shown answer against the pages it cites found no fact that is not in the pages. Two smaller things were
seen. A list can lose its heading: in one development answer, "Book 15 extra minutes" reads like advice to the patient
rather than something the studio offers. And a line that introduces a list may stand without a citation, which once
let through an inference: "Where it is done affects the price", about root canal treatment.

Cost and speed: $0.87 for the 44 questions that reached the model (one was refused by the search first), 2.0 cents per
question. About 4,300 tokens go in with each question, mostly the 5 pages. The full answer arrived in 1.6 seconds
(median, network included), the slowest in 3.9 seconds. The daily budget of $1.50 covers about 70 questions.

The expected facts were written before the run. A script compared them with the answers, then Claude (the AI assistant
that built this demo) read every answer and agreed with all 45 automatic verdicts. No person has checked them yet.

The 12 development questions, run the same day: 11 correct, 1 refused although the page has the answer (the same cause
as above), $0.25 ([details](eval/results/dev-live-2026-12-20.md)). Asked again after the change to the server checks:
12 correct, $0.25 ([details](eval/results/dev-live-2026-12-20-c3f62f1.md)). In that run no sentence was left out, so
it does not show the change at work: the model gave a citation for every sentence that needs one that time.

### What has been checked

- Search, citation checks, limits, the spend cap and the page work in automatic tests with scripted model responses.
- On 12 development questions the right page was always first or second among the 5 that would go to the model. The
  search was adjusted with these same 12 questions, so this says it was debugged, not how well it does on new ones.
- The search was also tried once on the 45 test questions, without changing anything afterwards. For 31 of the 32
  questions the pages answer, the expected page was among the 5 that go to the model. The miss is "Can you put me to
  sleep for a filling?": the page about nervous patients was not among them, so the chat will most likely refuse it.
- The page was checked in Chrome and with a browser script at 1440, 1024 and 375 pixels wide, with a stand-in for the
  model: the stops on the floor plan, the page with the marked sentence, the form after a refusal, the appointment
  request, the Escape key and keyboard focus, and reduced motion. The browser console showed no errors.
- The GitHub workflow built the Docker image and tested it, and the app runs on Azure from that image. The public page
  loaded in Chrome without errors.

- The chat of a company (see [Adapt it to a real business](#adapt-it-to-a-real-business)) was tried in Chrome on one
  computer, with a made-up shop, a stand-in for the model and a local mailbox: the button on a page at another address,
  the email with new questions, the owner's sign-in, an answer that was still there after a restart, and screens 390 and
  320 pixels wide.

### What has not been checked

- The chat of a company on a real website: over HTTPS, in the container, with a real mail server, on a real phone, in
  Safari or Firefox.
- Leaving out a sentence without a citation, on the real model. It was added after the run above and checked with
  scripted responses. Run through the new check, none of the 43 answers the two runs showed (32 test, 11 development)
  changes. The 2 replies that were thrown away were not kept, so whether they would now be shown is not known. In the
  second run of the 12 development questions no sentence was left out, so the step has not been seen at work yet.
- How the real answers look in the chat window. They were read as text; the window was tested with a stand-in.
- A second run. Each question was asked once, and the model's answers vary, so another run may differ.
- Conversations with follow-up questions. The test set asks each question in a new conversation.
- Languages other than English, many visitors at once, and a practice with many more pages than 24.
- A screen reader.

## How an answer is made

1. **Search.** The pages are split into sections. Keyword search (BM25 in SQLite) and a vector index (hashed word and
   letter features with a hand-written list of synonyms, no trained embedding model) each rank them. Close misspellings
   are corrected first. The two rankings are merged, and the best 5 whole pages are kept.
2. **First gate.** If no page shares a meaningful word with the question and there is no owner's answer to attach (see
   [What the owner adds](#what-the-owner-adds)), the chat refuses without calling the model. A greeting, a question with
   no topic and a question in another alphabet get a short hint, also without the model.
3. **Claude** (`claude-opus-5-5`) gets the 5 pages with the citations feature of the API turned on. Each sentence is a
   separate block, so a citation names an exact sentence.
4. **Checks on the server.** Every statement needs a citation. Without one may stand only a bare yes or no, a short line
   that introduces a list, or a sentence that says what is missing. Any other sentence without a citation is left out of
   the answer, and a line that introduces a list goes with it when its whole list goes. Every number, also one in words
   before a unit, must be in a cited page, even in a sentence that is left out. A number that only the patient wrote may
   be repeated next to one from the pages, or in a denial. The whole answer is thrown away, and the visitor gets the
   refusal, when a number fails this check, when a longer line that introduces a list has no citation (without it the
   list can mean the opposite), or when nothing with a citation would be left.
5. **The page** shows the checked answer. A click on a source opens the patient page with the cited sentence marked.

These checks prove that the cited sentence exists and that the numbers come from a cited page. They do not prove that
the answer reads the sentence correctly. That is what the 45 questions are for.

Leaving a sentence out can take context with it: a sentence that links two cited facts, or says which of them applies
to the patient, is gone, and the rest can read more abruptly. The log notes when a sentence was left out (reason
`removed_sentence_without_source`), without the text, so how often it happens can be counted.

After a refusal the visitor can type an email address and see the question that a front desk would get. The appointment
request works the same way. Both are built in the browser. Nothing is sent anywhere, and the address is not stored.

### What the owner adds

A question that the chat refuses, or answers only in part, goes on a list. In the demo the visitor plays the owner too:
a button under the reply opens the list, and after a refusal on a wide screen it opens by itself. An answer there can
have up to 600 characters.

From then on the model gets every answer on that list after the pages the search found, also when the search found none.
The search over the pages is unchanged, so the owner's answers cannot push a page out of the results. A citation of such
an answer reads "Answered by the practice" with its date, and the checks above apply to it as they do to a page. When an
answer and a page disagree, the model is told to follow the answer, because it is newer.

Each visitor has a separate list, reached by a random id, and nobody else gets those answers. A list holds the last 20
questions. The oldest one drops off when a new one comes, together with its answer.

**Tried on the real model with ten questions** (2026-12-24, $0.21,
[details](eval/results/owner-answers-live-2026-12-24.md)). Six of the ten questions ask about something an owner's
answer covers, and in all six the model used that answer and cited it. Two questions about the pages were answered from
the right page, and two whose answer is nowhere were refused. No reply has a wrong fact or a wrong source, and three
have a remark. In a question with two parts the model added that it could not find a price nobody had asked for, and the
app marks such a reply as partial: the chat window then shows the email form, and the question goes on the owner's list.
One reply opens with a bare "Yes." before "From January", and one adds three true sentences about insurance and payment
plans to a question about a student discount.

**The extra line came back, and is fixed for that question** (2026-12-25, 33 questions, $0.76,
[details](eval/results/owner-answers-live-2026-12-24.md#follow-up-on-2026-12-25)). With the code unchanged, it came in 4
of 7 replies to the same question. The note that goes to the model together with an owner's answer now says that a part
is missing only when the patient asked for it. After that the line came in none of 11 replies, and in 4 of 4 replies
where a part really is missing the chat still said so. Almost all of this is one question asked again and again, so it
is no promise for other questions. The main instructions did not change.

Both runs were made by a test script on the builder's computer, which put the owner's answers on the list itself. They
did not go through the public address or the chat window. Claude wrote the questions and read the answers, and no person
has checked them yet. The automatic tests and the checks in a browser use a stand-in for the model, and the 45 questions
above were asked before this part existed.

Neither run had a question where a page and an owner's answer flatly contradict each other, so the rule that the owner's
answer wins is still untested on the real model. The nearest case is the Saturday question: the page lists Saturday as
closed, the owner's answer opens it from January, and the model answered from the owner's answer.

## What protects the API key

| Limit | Value | Holds after a restart |
|---|---|---|
| Question length | 500 characters | yes |
| Questions per visitor | 10 a minute, 20 a day, 2 at the same time | no |
| Model calls at the same time | 3 | yes |
| Spend per day, counted by the app | $1.50 | no |
| Spend per month, set in Claude Console | $10 (set by hand on the workspace) | yes |

The app reserves the highest possible cost of a call before it makes it, then corrects it to the real cost. When the day's
money is used up, the chat still lists the closest pages and says that the answers are paused. The counters live in the
memory of one process, so the app must run as a single copy.

## What is kept

This is about the demo. A client's chat also keeps questions, answers and email addresses on disk: see the end of
[docs/client-setup.md](docs/client-setup.md).

- **In the memory of the server:** the last turns of a chat for about 30 minutes, for follow-up questions, and the network
  address of a visitor for a day, to count questions. Also the visitor's list of questions the pages did not cover and
  the answers written as the owner, for about 30 minutes after the last use. A restart deletes all of it.
- **In the log:** the outcome, the time, the token counts and the cost. Not the question and not the answer.
- **In the visitor's browser:** the last 20 answers, until the tab is closed. There are no cookies.
- **At Anthropic:** the question, the earlier turns, the 5 pages and the answers written as the owner go to the Claude API.
  The page asks visitors to leave out names and health details.

## Run it

Python 3.12 or newer.

```
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt     # .venv/bin on Linux and macOS
.venv/Scripts/python -m helpdesk.server               # http://127.0.0.1:8000
```

Without credentials the chat only lists the closest pages and says so. For real answers use one of these:

- `ant auth login`, then start the server with `HELPDESK_LIVE=1`
- set `ANTHROPIC_API_KEY`

Tests: `python -m pytest` and `ruff check .`

## Run the 45 questions

```
python -m eval.run --url https://your-address
```

The run on 2026-12-20 took under 8 minutes and cost $0.87. One full run fits in the daily budget of $1.50, a second
one on the same day may not. A visitor gets only 20 questions a day, so deploy with `-PerDay 100` for the run and without
it afterwards. An interrupted run goes on with `--resume`.

`eval/questions.json` holds 32 questions that the pages answer, 10 that they do not, and 3 attempts to manipulate the
chat. None of them is one of the 12 development questions or a question on the home page; a test checks this. The
expected facts were written from the pages before the first run, and the questions were not used to adjust the search.
A script checks that the facts are in the answer, that it does not open with the wrong yes or no, and that the right page
is cited. Then every answer is read. A verdict changed after reading goes into `eval/review.json` with a reason, and the
report lists each one. The file names the run it belongs to and is ignored for any other run.

Results: `eval/results/report.md` and `eval/results/latest.json`. They are part of the image, so the home page shows them
only after a new deployment, and only if they come from the real model and somebody has read the answers. A deployment
restarts the app and sets the counters in its memory to zero.

## Deploy to Azure Container Apps

The app runs as one small copy that is always on (0.25 vCPU, 0.5 GiB), so that nobody waits for a cold start.

1. The CI workflow builds the image and puts it in the GitHub Container Registry on a push to `main`. Make the package
   public there, otherwise Azure cannot download it.
2. `./infra/deploy.ps1 -Image ghcr.io/<owner>/<repository>:<commit>` creates a resource group with an identity and a Key
   Vault, then stops and prints the command for entering the Claude key.
3. Enter the key with that command (`infra/set-key.ps1`) and run the script again. It starts the app and prints the
   address.

The script expects an existing Container Apps environment (`-EnvironmentGroup` and `-EnvironmentName`).

To remove the demo, revoke its key in Claude Console, delete the resource group, and then run
`az keyvault purge --name <vault>`. Without the last step Azure keeps the deleted vault, with the key in it, for 7 days.

## Turn existing pages into articles

`importer` reads web pages, Word files (.docx) and PDF files with selectable text, and writes them as articles:

```
.venv/Scripts/pip install -r requirements-import.txt
.venv/Scripts/python -m importer prices.pdf policy.docx https://example.com/faq --out drafts --category "Treatments"
```

It runs on the developer's computer and is not part of the chat or its container. It uses no AI model, so it cannot
reword anything: headings, lists and tables are rebuilt from the layout. After each file it compares the numbers in the
source with the numbers in the article and lists the ones that are missing, so a lost price is noticed. It never
overwrites a file. A person still reads every article before the chat answers from it.

What it does not read: scans, text inside pictures, files with a password, old .doc files, and pages that a browser
builds with JavaScript. It says so when it meets one. A PDF with two columns of text comes out mixed, with a warning.

What it leaves out, with a warning: crossed-out text on web pages and in Word, such as an old price, text around the
main part of a web page, hidden text, headers, footers and footnotes in Word, and lines that repeat on every page of a
PDF. What it keeps, with a warning: hidden parts of a web page, because they are usually answers that open with a
click, and crossed-out text in a PDF, because there the line is only a drawing.

Checked on 2026-12-25: the 24 articles of this demo were turned into web pages, into PDF files from Edge and Word, and
into Word files saved by Word, and read back. All came back with the same title and text, except for bold type, which is
not kept. Files from a real practice have not been tried yet.

## Adapt it to a real business

`HELPDESK_BUSINESS=client/business.toml` turns the demo into the chat of one company. The file names the company, its
pages, the websites that may show the chat and the mailbox for new questions; `business.example.toml` explains each
setting. The company then gets a chat button for its own website with one script tag, a page with a password where it
answers what its pages do not, answers that survive a restart, and an email when new questions wait. The demo's home
page, results page and booking form are switched off. [docs/client-setup.md](docs/client-setup.md) goes through it step
by step.

Still to do for each company: check its pages after import, write a new test set from them, and look at the word list in
`helpdesk/text.py`, which is written for this practice.

Before patients type health details into it, check what the health data rules that apply to the practice (in the US,
HIPAA) require of a chat that sends their messages to an outside service.

The search and the citations grew out of [smart-notes-ai](https://github.com/momchilborisov05-eng/smart-notes-ai), and the
chat and the limits out of [shopify-shopping-assistant](https://github.com/momchilborisov05-eng/shopify-shopping-assistant).
The design notes are in `docs/superpowers`. The files dated 2026-12-17 describe the first version, a shop for e-bike
parts, which this practice replaced.

The fonts are Sofia Sans Extra Condensed and Golos Text, under the licences in `web/static/fonts`.

The home page's scroll story (`web/static/scroll.js`) uses two libraries, served from `web/static/vendor` so the page
loads nothing from another site: GSAP 3.15.1 with ScrollTrigger, under GreenSock's standard licence
(https://gsap.com/standard-license), and Lenis 1.3.32, under the MIT licence in `web/static/vendor/lenis-LICENSE.txt`.
With "reduce motion" on, or if either library fails to load, the page stays as the static floor plan.
