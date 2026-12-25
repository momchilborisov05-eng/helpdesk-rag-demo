# Put the chat on a client's website

What the client gets: a button at the bottom right of their website that opens the chat, answers taken only from their
own pages with the source under each one, a page with a password where they answer what the chat could not, and an
email when new questions wait.

You need: the client's texts, a server or a container host with HTTPS, an address for the chat such as
`chat.example.com`, the client's own Anthropic API key, and a mailbox that may send email.

Do not use this for a business that receives health details or other sensitive data through the chat until someone has
checked which rules apply to it. Visitors' messages go to the Claude API.

## 1. Make the client's folder

Keep it outside this repository, because it will hold the client's data:

```
client/
  business.toml    a copy of business.example.toml
  pages/           the client's texts, one .md file per topic
  data/            empty; the chat keeps the questions and the owner's answers here
```

`python -m importer` turns PDF, Word and web pages into drafts for `pages/` (see the README). Read every draft next to
the original before it goes in: the chat repeats what the pages say, mistakes included. The chat reads the pages when it
starts, so restart it after a change.

Fill in `business.toml`. Each setting is explained in the file. If something is wrong, the server does not start and
says which line to correct.

## 2. Set the passwords and keys

These go in the secret settings of the host and nowhere else, not in a file and not in a chat message:

| Name | What it is |
|---|---|
| `HELPDESK_BUSINESS` | the path of `business.toml` (not a secret) |
| `HELPDESK_OWNER_PASSWORD` | the password of the owner's page, 12 characters or more |
| `ANTHROPIC_API_KEY` | the client's own key; the client types it in |
| `HELPDESK_SMTP_PASSWORD` | the password of the mailbox, if it has one |
| `HELPDESK_DAILY_BUDGET_USD` | the chat stops asking the model after this much in a day |
| `TRUSTED_PROXY_HOPS` | how many proxies stand in front of the chat: usually `1`, or `0` when there is none |

`TRUSTED_PROXY_HOPS` decides whose address the limits are counted for. If it is too low, all visitors share one limit.
If it is too high, a visitor can pretend to be somebody else and go around the limits.

## 3. Start it

On this computer, without a key, to look at it:

```
HELPDESK_BUSINESS=client/business.toml HELPDESK_OWNER_PASSWORD=... python -m helpdesk.server
```

In a container:

```
docker build -t helpdesk .
docker run -p 8000:8000 -v /srv/client:/client -e HELPDESK_BUSINESS=/client/business.toml \
  -e HELPDESK_OWNER_PASSWORD -e ANTHROPIC_API_KEY -e HELPDESK_SMTP_PASSWORD -e TRUSTED_PROXY_HOPS=1 helpdesk
```

- The container runs as the user `app`, which needs the right to write in `/client/data`.
- `data/` must be on a disk that survives a restart and a new version. A container host without such a disk loses the
  owner's answers. Use a real disk and not a network share: the answers are in an SQLite file.
- Run one copy of the server. A conversation lives in the memory of the copy that started it.
- The address needs HTTPS. The sign-in cookie is not sent without it, except on `localhost`.
- Make a backup of `data/` part of the host's normal backups. Those copies hold visitors' questions and email
  addresses too.

## 4. Put it on the website

One line before `</body>` on every page that should have the chat:

```html
<script src="https://chat.example.com/embed.js" defer></script>
```

The address of the website must be in `sites`, with and without `www` if both are in use. On any other address the button
opens a window that says "Opening the chat" and, after 12 seconds, "The chat did not open. Please try again later." If
the website has a content security policy, it must allow the chat's address in `script-src` and in `frame-src`.

`https://chat.example.com/` shows the same chat on a page of its own, for a link in an email or a QR code.

## 5. Check it before the client sees it

1. `python -m helpdesk.mail client/business.toml` sends one test letter to the address in `to`. Look for it in the spam
   folder as well.
2. On the client's website, on a computer and on a phone: open the chat, ask something the pages answer, and compare the
   answer with the page it names.
3. Ask something the pages do not answer. Leave an email address. Wait for the letter.
4. Open `https://chat.example.com/owner`, sign in, answer the question and press "Publish". Ask the same question again
   in the chat, in other words.
5. Restart the server and look at `/owner` again. The answer must still be there.
6. Write 20 to 30 real questions with the client, some of which the pages do not answer. Go through the answers
   together. `eval/` holds the test of the demo, as an example of how to write them down.

If the chat misses pages because visitors use other words than the pages do, add pairs of words to the list in
`helpdesk/text.py`. It is written for the dental demo.

## What is kept, for the client's privacy notice

- Questions the pages do not answer, with the visitor's question before it, until the owner deletes them or a limit is
  reached. The chat tells the visitor that the question is saved.
- An email address, only if the visitor leaves it.
- The visitor's network address, in memory, for a day, to count questions.
- Each question goes to the Claude API together with the pages that may answer it.
