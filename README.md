# Front desk chat demo for a dental practice (RAG with Claude)

A chat for a dental practice's website that answers only from the practice's patient pages. Every answer points to the
exact sentence it came from. When the pages do not cover the question, the chat says so and offers to pass the question
to the front desk. Visitors can also fill in an appointment request.

The practice, Ollander Dental Studio, is invented. It has 24 patient pages written for this demo (booking, cancelling,
prices, insurance, treatments, getting there). Nobody there can treat you, and the page says so at the top at all times.
The page shows no phone number, email address or staff names.

The home page has a floor plan of the practice. Each of the 6 stops on a patient's way through it asks the chat a
question, and further down are questions the pages answer, questions they do not, and two attempts to trick the chat.

## Status

| | |
|---|---|
| Public address | Not deployed yet |
| Test with 45 questions on the real model | **Not run yet, so there are no quality numbers here** |
| Automatic tests | 173 tests pass on a local run. They use a stand-in for the model and never call the Claude API |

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

### What has not been checked

- How often the real model answers correctly, refuses correctly, or gets something wrong.
- Response time and cost per question with the real model.
- Conversations with follow-up questions. The test set asks each question in a new conversation.
- Languages other than English, many visitors at once, and a practice with many more pages than 24.
- The Docker image, the GitHub workflow and the Azure deployment. None of them has run yet.
- A screen reader.

After the run, this section will hold the numbers, including the wrong answers, and link to the full report with every
question and answer.

## How an answer is made

1. **Search.** The pages are split into sections. Keyword search (BM25 in SQLite) and a vector index (hashed word and
   letter features with a hand-written list of synonyms, no trained embedding model) each rank them. Close misspellings
   are corrected first. The two rankings are merged, and the best 5 whole pages are kept.
2. **First gate.** If no page shares a meaningful word with the question, the chat refuses without calling the model.
   A greeting, a question with no topic and a question in another alphabet get a short hint, also without the model.
3. **Claude** (`claude-opus-5-5`) gets the 5 pages with the citations feature of the API turned on. Each sentence is a
   separate block, so a citation names an exact sentence.
4. **Checks on the server.** Every statement needs a citation. Without one may stand only a bare yes or no, a line that
   introduces a list, or a sentence that says what is missing. Every number, also one in words before a unit, must be in a
   cited page. A number that only the patient wrote may be repeated next to one from the pages, or in a denial. An answer
   that fails any of these checks is thrown away, and the visitor gets the refusal.
5. **The page** shows the checked answer. A click on a source opens the patient page with the cited sentence marked.

These checks prove that the cited sentence exists and that the numbers come from a cited page. They do not prove that
the answer reads the sentence correctly. That is what the 45 questions are for.

After a refusal the visitor can type an email address and see the question that a front desk would get. The appointment
request works the same way. Both are built in the browser. Nothing is sent anywhere, and the address is not stored.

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

- **In the memory of the server:** the last turns of a chat for about 30 minutes, for follow-up questions, and the network
  address of a visitor for a day, to count questions. A restart deletes both.
- **In the log:** the outcome, the time, the token counts and the cost. Not the question and not the answer.
- **In the visitor's browser:** the last 20 answers, until the tab is closed. There are no cookies.
- **At Anthropic:** the question, the earlier turns and the 5 pages go to the Claude API. The page asks visitors to leave
  out names and health details.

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

It takes about 6 minutes plus the answering time. The planned cost is $0.45 to $0.95, an estimate from the size of the
pages that go to the model and the price list, not a measurement. One full run fits in the daily budget of $1.50, a second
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

## Adapt it to a real practice

Replace the Markdown files in `content/articles`, the term list in `helpdesk/text.py`, the practice's name in the
instructions in `helpdesk/answer.py`, and the floor plan and its questions in `web/index.html`. The chat is one script
tag, and it talks to the server that serves the script. Still to add for a real practice: permission for the practice's
own domain to call the server (CORS), a place where questions and appointment requests arrive, and a new test set
written from the practice's own pages. Before patients type health details into it, check what the health data rules
that apply to the practice (in the US, HIPAA) require of a chat that sends their messages to an outside service.

The search and the citations grew out of [smart-notes-ai](https://github.com/momchilborisov05-eng/smart-notes-ai), and the
chat and the limits out of [shopify-shopping-assistant](https://github.com/momchilborisov05-eng/shopify-shopping-assistant).
The design notes are in `docs/superpowers`. The files dated 2026-12-17 describe the first version, a shop for e-bike
parts, which this practice replaced.

The fonts are Sofia Sans Extra Condensed and Golos Text, under the licences in `web/static/fonts`.
