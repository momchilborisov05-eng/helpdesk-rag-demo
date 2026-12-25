// The front desk chat. One script tag adds it to a page:  <script src=".../static/widget.js" defer></script>
// Everything lives in a shadow root, so the page's styles and the chat's styles cannot disturb each other.
// A company's chat pages carry a block of settings (see helpdesk/embed.py). Without it this is the chat of the demo.
(() => {
  "use strict";
  if (window.helpdesk) return;
  const BASE = new URL("..", document.currentScript.src);
  const url = (path) => new URL(path, BASE).href;
  const STORE = "helpdesk-chat";
  const LIMIT = 500;
  const wide = matchMedia("(min-width: 900px)");
  const mouse = matchMedia("(pointer: fine)");
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const glide = () => (calm.matches ? "auto" : "smooth");

  // The company whose chat this is, or null in the demo.
  const settings = document.getElementById("helpdesk-settings");
  const business = settings ? JSON.parse(settings.textContent) : null;

  // The words of the demo. A company's chat replaces those that speak of the demo or of a dentist.
  const words = {
    name: "Ollander chat",
    tagline: "Demo practice. AI answers from 24 patient pages.",
    greeting: "What would you like to know before your visit?",
    placeholder: "Ask about visits, prices or payment",
    searching: "Searching the patient pages",
    from: " from the practice",
    answered: "Answered by the practice",
    written: "Written by the practice",
  };
  const NOT_A_QUESTION = {
    hello: "Hello. Ask me about visits, prices, payment or your first appointment.",
    language: "This demo only reads and writes English. Please ask your question in English.",
    unclear: "I can’t tell what this is about. Name the treatment, the visit or the payment, and I’ll look it up.",
  };
  const WHY_NO_ANSWER = {
    daily_budget: "The demo has used up its budget for today, so no answer is written. These pages are the closest match:",
    busy: "Too many questions are being answered at this moment. Ask again in a minute, or look here:",
    no_key: "Written answers are switched off on this server. These pages are the closest match:",
  };
  if (business) {
    Object.assign(words, {
      name: business.name,
      tagline: business.intro,
      greeting: "How can we help?",
      placeholder: "Type your question",
      searching: "Searching the help pages",
      from: ` from ${business.name}`,
      answered: `Answered by ${business.name}`,
      written: `Written by ${business.name}`,
    });
    NOT_A_QUESTION.hello = "Hello. Ask me your question.";
    NOT_A_QUESTION.language = "This chat only reads and writes English. Please ask your question in English.";
    NOT_A_QUESTION.unclear = "I can’t tell what this is about. Please say a little more, and I’ll look it up.";
    WHY_NO_ANSWER.daily_budget = "The chat has used up its budget for today, so no answer is written. "
      + "These pages are the closest match:";
  }

  // Text is always set as text, never as HTML, so nothing a visitor or the model writes can become markup.
  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (key === "label") node.setAttribute("aria-label", value);
      else node[key] = value;
    }
    node.append(...children.filter((child) => child !== null && child !== undefined));
    return node;
  }

  function icon(d) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", d);
    svg.append(path);
    return svg;
  }
  const CLOSE = "M6 6l12 12M18 6L6 18";
  const BACK = "M15 5l-7 7 7 7";
  const SEND = "M12 19V6M6 11.5l6-6 6 6";

  function iconButton(label, path, onclick) {
    return el("button", { type: "button", className: "icon", title: label, label, onclick }, icon(path));
  }

  // ---------------------------------------------------------------- the parts of the chat

  const host = el("div", { id: "helpdesk", hidden: true });
  const root = host.attachShadow({ mode: "open" });
  // Shown only once its styles are there, so a visitor never sees the bare form.
  root.append(el("link", { rel: "stylesheet", href: url("static/widget.css"), onload: () => {
    host.hidden = false;
    if (business) showFilled();
  } }));

  const log = el("div", { className: "log", role: "log", tabIndex: 0, label: "Messages" });
  log.addEventListener("scroll", () => log.classList.toggle("scrolled", log.scrollTop > 4), { passive: true });
  const input = el("textarea", {
    rows: 1, placeholder: words.placeholder, enterKeyHint: "send", label: "Your question",
  });
  const send = el("button", { type: "submit", className: "send", title: "Send", label: "Send" }, icon(SEND));
  const form = el("form", { className: "ask", onsubmit: submit }, input, send);
  const tooLong = el("p", { className: "over", role: "status" });
  const fresh = el("button", { type: "button", className: "plain", onclick: restart }, "New chat");
  // The way to the owner's side. It is there once the visitor's list of unanswered questions exists.
  const ownerBar = el("button", { type: "button", className: "owner-bar", hidden: true, onclick: (event) => openOwner(event.currentTarget) },
    el("b", {}, "Owner’s side"), el("span", {}, "Questions the pages did not answer"));
  const chat = el("section", { className: "chat" },
    el("header", {},
      el("div", {}, el("h2", {}, words.name), el("p", {}, words.tagline)),
      fresh,
      business && !business.embedded ? null : iconButton("Close the chat", CLOSE, close)),
    business ? null : ownerBar,
    log,
    tooLong,
    form,
    el("p", { className: "small" }, "English only. Questions go to the Claude API, so leave out personal details."));
  const page = el("section", { className: "article", hidden: true });
  const panel = el("div", { className: "panel", hidden: true, role: "dialog", label: words.name }, page, chat);
  const launcher = el("button", { type: "button", className: "launcher", label: "Open the chat", onclick: () => open() }, el("span", { className: "long" }, "Open the chat"), el("span", { className: "short" }, "Chat"));
  root.append(panel);
  // A company's chat fills its own page and is always open. The button on the company's website belongs to embed.js.
  if (business) {
    host.toggleAttribute("data-full", true);
    panel.style.setProperty("--bar", business.colour);
    panel.style.setProperty("--rose", business.colour);
    panel.style.setProperty("--rose-dark", `color-mix(in srgb, ${business.colour} 80%, black)`);
    panel.style.setProperty("--tint", `color-mix(in srgb, ${business.colour} 16%, white)`);
    launcher.textContent = business.button;
  } else root.append(launcher);

  let conversation = null;
  let messages = []; // [{ question, reply }], so that a reload keeps the chat. An email address is never in here.
  let waiting = false;
  let opener = null;
  let articleOpener = null;
  let articleRequest = 0;
  let desk = null; // the id of this visitor's list of questions that the pages could not answer
  const drafts = new Map(); // what the owner has typed and not published yet, by question number

  // ---------------------------------------------------------------- opening and closing

  // On a narrow screen the chat covers the page, and a patient page covers the chat. What is covered cannot be reached.
  let covered = [];
  function cover() {
    const full = !panel.hidden && !wide.matches;
    covered.forEach((node) => { node.inert = false; });
    covered = full ? [...document.body.children].filter((node) => node !== host && !node.inert) : [];
    covered.forEach((node) => { node.inert = true; });
    chat.inert = full && !page.hidden;
    if (full) panel.setAttribute("aria-modal", "true");
    else panel.removeAttribute("aria-modal");
  }
  wide.addEventListener("change", cover);

  function open(from) {
    if (from) opener = from;
    if (panel.hidden) {
      panel.hidden = false;
      launcher.hidden = true;
      host.toggleAttribute("data-open", true);
      cover();
      if (!log.childElementCount) greet();
      log.scrollTop = log.scrollHeight;
    }
    // On a phone the keyboard would cover the chat, so only a mouse user lands in the text field.
    if (mouse.matches) input.focus({ preventScroll: true });
    else if (!root.activeElement) log.focus({ preventScroll: true });
  }

  function close() {
    if (business) { // only the website around the frame can hide the chat. The message carries nothing private.
      if (business.embedded) window.parent.postMessage({ helpdesk: "close" }, "*");
      return;
    }
    closeArticle();
    panel.hidden = true;
    launcher.hidden = false;
    host.toggleAttribute("data-open", false);
    cover();
    (opener && opener.isConnected ? opener : launcher).focus({ preventScroll: true });
    opener = null;
  }

  // The styles arrive after the chat has opened itself, and a hidden field cannot take the focus.
  const land = () => (mouse.matches ? input : log).focus({ preventScroll: true }); // see open() about phones
  function showFilled() {
    log.scrollTop = log.scrollHeight;
    if (business.embedded) window.parent.postMessage({ helpdesk: "ready" }, "*");
    else land();
  }
  if (business && business.embedded) {
    window.addEventListener("message", (event) => {
      if (event.source !== window.parent || !event.data || event.data.helpdesk !== "open") return;
      land();
    });
  }

  function restart() {
    if (waiting) return;
    conversation = null;
    messages = [];
    save();
    closeArticle();
    log.replaceChildren();
    greet();
    input.focus();
  }

  // On a phone the chat covers the page, so Escape closes it wherever the focus is.
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || panel.hidden) return;
    if (wide.matches && !event.composedPath().includes(host)) return;
    if (page.hidden) close();
    else closeArticle();
  });

  // ---------------------------------------------------------------- messages

  function greet() {
    const suggest = (question) => el("button", { type: "button", onclick: () => ask(question) }, question);
    bubble(el("p", {}, words.greeting));
    log.append(el("div", { className: "suggest" },
      // The demo's questions are written out here because tests/test_eval.py reads them from this file.
      ...(business ? business.suggestions.map(suggest)
        : ["When are you open on Fridays?", "How late can I cancel without paying?"].map((question) => suggest(question))),
      business ? null
        : el("button", { type: "button", className: "book", onclick: (event) => appointment(event.currentTarget) },
          "Request an appointment")));
  }

  function bubble(...content) {
    const node = el("div", { className: "bubble" }, ...content);
    log.append(node);
    return node;
  }

  // Puts the question at the top of the list, so that a long answer can be read from its beginning.
  function toQuestion(node) {
    log.scrollTo({ top: node.offsetTop - 56, behavior: glide() });
  }

  function grow() {
    const atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 4;
    input.rows = 1;
    while (input.rows < 5 && input.scrollHeight > input.clientHeight) input.rows += 1;
    const over = input.value.trim().length - LIMIT;
    tooLong.textContent = over > 0 ? `Shorten your question by ${over} character${over === 1 ? "" : "s"} to send it.` : "";
    send.disabled = waiting || over > 0;
    if (atEnd) log.scrollTop = log.scrollHeight; // a higher text field must not hide the last message
  }
  input.addEventListener("input", grow);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) submit(event);
  });

  function submit(event) {
    event.preventDefault();
    const question = input.value.trim();
    if (!question || waiting || question.length > LIMIT) return;
    input.value = "";
    grow();
    ask(question);
  }

  async function ask(question, from) {
    open(from);
    if (waiting) { // one answer at a time: the next question waits in the text field
      if (!input.value.trim()) input.value = question;
      grow();
      return;
    }
    waiting = true;
    send.disabled = fresh.disabled = true;
    if (!wide.matches) closeArticle();
    const asked = el("p", { className: "asked" }, question);
    log.append(asked);
    const stage = bubble(el("p", { className: "stage" }, words.searching));
    stage.classList.add("working");
    toQuestion(asked);
    try {
      const reply = await request(question, ({ articles, answers }) => {
        const count = (number, one) => number && `${number} ${one}${number === 1 ? "" : "s"}`;
        const found = [count(articles.length, "page"), count(answers, "answer")].filter(Boolean).join(" and ");
        stage.replaceChildren(
          el("p", { className: "stage" }, `Reading ${found}${answers ? words.from : ""}`),
          el("ul", {}, ...articles.map((article) => el("li", {}, article.title))));
        toQuestion(asked);
      });
      stage.remove();
      conversation = reply.conversation;
      useDesk(reply.desk);
      messages.push({ question, reply });
      save();
      const first = show(question, reply);
      toQuestion(asked);
      if (first && wide.matches && !panel.hidden) openArticle(first.slug, first.ranges);
      else if (wide.matches && !panel.hidden && reply.asked && !business) openOwner();
      else if (wide.matches) closeArticle();
    } catch (problem) {
      stage.remove();
      const text = problem.shown || "The server did not answer. Check your connection and try again.";
      const failed = bubble(el("p", {}, text),
        el("button", { type: "button", className: "plain", onclick: () => {
          if (!waiting) { asked.remove(); failed.remove(); }
          ask(question);
        } }, "Ask again"));
      toQuestion(asked);
    } finally {
      waiting = fresh.disabled = false;
      grow();
    }
  }

  async function request(question, onReading) {
    const response = await fetch(url("api/chat"), {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ message: question, conversation, desk }),
      signal: AbortSignal.timeout(130_000),
    });
    if (!response.ok) {
      const problem = await response.json().catch(() => ({}));
      const wait = problem.retry_after;
      const when = !wait ? "" : wait <= 90 ? ` Try again in ${wait} seconds.` : " Try again tomorrow.";
      throw Object.assign(new Error("refused"), { shown: problem.message && problem.message + when });
    }
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) throw new Error("The stream ended without an answer");
      buffer += value;
      let end;
      while ((end = buffer.indexOf("\n\n")) >= 0) {
        const lines = buffer.slice(0, end).split("\n");
        buffer = buffer.slice(end + 2);
        const name = lines.find((line) => line.startsWith("event: "));
        const data = lines.find((line) => line.startsWith("data: "));
        if (!name || !data) continue;
        const payload = JSON.parse(data.slice(6));
        if (name === "event: reading") onReading(payload);
        if (name === "event: answer") return payload;
      }
    }
  }

  // Draws one reply. Returns the first source with its sentences, for the page beside the chat.
  function show(question, reply) {
    if (NOT_A_QUESTION[reply.outcome]) {
      bubble(el("p", {}, NOT_A_QUESTION[reply.outcome]));
      return null;
    }
    if (reply.outcome === "search_only") {
      bubble(
        el("p", {}, WHY_NO_ANSWER[reply.reason] || "The answer could not be written just now. These pages are the closest match:"),
        el("ul", { className: "sources" }, ...reply.closest.map((a) => el("li", {}, articleButton(a.title, a.slug, [])))));
      return null;
    }
    if (reply.outcome === "refusal") {
      const said = reply.parts.map((part) => el("p", {}, part.text));
      if (business) {
        bubble(...said, reply.asked ? contactForm(reply) : null);
        return null;
      }
      bubble(...said,
        el("p", {}, "The front desk can look at it. Leave your email and they get your question."),
        ticketForm(question, reply),
        ownerButton(reply));
      return null;
    }
    const used = new Map(reply.sources.map((source) => [source.n, []]));
    reply.parts.forEach((part) => part.cites.forEach((cite) => used.get(cite.n).push(...cite.ranges)));
    const node = bubble(...paragraphs(reply, used));
    node.append(el("ol", { className: "sources" }, ...reply.sources.map((source) => {
      const button = articleButton(source.title, source.slug, used.get(source.n));
      button.prepend(el("b", {}, String(source.n)));
      if (source.answered) button.lastChild.append(el("small", {}, `${words.answered}, ${longDate(source.answered)}`));
      return el("li", {}, button);
    })));
    if (reply.outcome === "partial" && business) {
      if (reply.asked) node.append(contactForm(reply));
    } else if (reply.outcome === "partial") {
      node.append(el("p", {}, "The front desk can answer the rest. Leave your email with the question."), ticketForm(question, reply));
      const owner = ownerButton(reply);
      if (owner) node.append(owner);
    }
    if (!business && reply.sources.some((source) => source.slug === "book-an-appointment")) {
      node.append(el("button", { type: "button", className: "book", onclick: (event) => appointment(event.currentTarget) }, "Request an appointment"));
    }
    const first = reply.sources[0];
    return { slug: first.slug, ranges: used.get(first.n) };
  }

  function articleButton(title, slug, ranges) {
    return el("button", { type: "button", onclick: (event) => openArticle(slug, ranges, event.currentTarget) }, el("span", {}, title));
  }

  // The answer is plain text with "- " lists. Each cited part is followed by its source number.
  function paragraphs(reply, used) {
    const blocks = [];
    let list = null;
    let current = null;
    function start(line) {
      const bullet = /^\s*[-•]\s+/.exec(line);
      if (!bullet) {
        list = null;
        blocks.push(current = el("p"));
        return line;
      }
      if (!list) blocks.push(list = el("ul"));
      list.append(current = el("li"));
      return line.slice(bullet[0].length);
    }
    for (const part of reply.parts) {
      let last = current;
      part.text.split("\n").forEach((line, i) => {
        if (i > 0) current = null;
        if (!current) {
          if (!line.trim()) return;
          line = start(line);
        }
        current.append(line);
        last = current;
      });
      for (const cite of last ? part.cites : []) {
        const source = reply.sources.find((s) => s.n === cite.n);
        last.append(el("button", {
          type: "button", className: "cite", label: `Source ${cite.n}: ${source.title}`,
          onclick: (event) => openArticle(source.slug, cite.ranges, event.currentTarget, used.get(cite.n)),
        }, String(cite.n)));
      }
    }
    return blocks;
  }

  // ---------------------------------------------------------------- leaving an email address, in a company's chat

  // The server has already kept the question. The address is what lets the company reply.
  function contactForm(reply) {
    const thanks = () => el("p", { role: "status", tabIndex: -1 },
      `Thank you. ${business.name} has your question and your email.`);
    if (reply.emailed) return thanks();
    const email = el("input", {
      type: "email", required: true, maxLength: 254, autocomplete: "email", placeholder: "you@example.com",
      label: "Your email", oninput: () => email.removeAttribute("aria-invalid"),
    });
    const wrong = el("p", { className: "wrong", role: "alert" });
    const button = el("button", { type: "submit" }, "Send");
    const node = el("form", {
      className: "ticket-form",
      onsubmit: async (event) => {
        event.preventDefault();
        wrong.textContent = "";
        button.disabled = true;
        let response;
        try {
          response = await fetch(url("api/contact"), {
            method: "POST",
            headers: { "content-type": "application/json" },
            body: JSON.stringify({ receipt: reply.asked, email: email.value.trim() }),
            signal: AbortSignal.timeout(30_000),
          });
        } catch {
          wrong.textContent = "Your email was not sent. Check your connection and send it again.";
          button.disabled = false;
          return;
        }
        if (response.ok) {
          reply.emailed = true; // so that a reload does not ask again. The address itself is not kept.
          save();
          const done = thanks();
          node.replaceWith(done);
          done.focus({ preventScroll: true });
        } else if (response.status === 404) {
          reply.asked = null;
          save();
          node.replaceWith(el("p", { role: "status" }, "That took too long, so please ask the question again."));
        } else {
          const refused = await response.json().catch(() => ({}));
          wrong.textContent = refused.message || "Your email was not sent. Please send it again.";
          button.disabled = false;
          if (response.status === 400) {
            email.setAttribute("aria-invalid", "true");
            email.focus();
          }
        }
      },
    },
    el("p", { className: "lead" }, `Leave your email and ${business.name} will reply to you.`),
    el("div", {}, email, button),
    wrong,
    el("p", {}, "Your question is saved so that the team can answer it."));
    return node;
  }

  // ---------------------------------------------------------------- handing a question to the front desk

  function ticketForm(question, reply) {
    const email = el("input", { type: "email", required: true, autocomplete: "email", placeholder: "you@example.com", label: "Your email" });
    const node = el("form", {
      className: "ticket-form",
      onsubmit: (event) => {
        event.preventDefault();
        const card = ticket(email.value.trim(), question, reply);
        node.replaceWith(card);
        card.scrollIntoView({ block: "nearest", behavior: glide() });
        card.focus({ preventScroll: true });
      },
    }, el("div", {}, email, el("button", { type: "submit" }, "Show the ticket")),
    el("p", {}, "This is a demo: nothing is sent, and your email does not leave this page."));
    return node;
  }

  function ticket(email, question, reply) {
    const row = (name, value) => (value ? [el("dt", {}, name), el("dd", {}, value)] : []);
    const at = messages.findIndex((m) => m.reply === reply);
    const before = messages.slice(0, Math.max(at, 0)).slice(-2).map((m) => m.question).join(" / ");
    return el("div", { className: "ticket", tabIndex: -1 },
      el("p", { className: "stamp" }, "Not sent"),
      el("h3", {}, "The question the front desk would get"),
      el("dl", {},
        ...row("Reply to", email),
        ...row("Question", question),
        ...row("Asked before", before),
        ...row("Closest pages", reply.closest.map((a) => a.title).join(", ") || "None")),
      el("p", {}, "In a real practice this goes to the front desk’s inbox. A question that comes back often is the next patient page to write."));
  }

  // ---------------------------------------------------------------- asking for an appointment

  const REASONS = ["New patient exam", "Check-up", "Cleaning", "Check-up and cleaning", "Check-up for a child"];
  const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"];
  const TIMES = ["Any time", "Morning", "Afternoon", "After 5 pm, Tuesdays only"];
  let requestForm = null; // the open form, so that asking twice does not add a second one

  function appointment(from) {
    open(from);
    if (!requestForm || !requestForm.isConnected) {
      requestForm = appointmentForm();
      log.append(requestForm);
    }
    requestForm.scrollIntoView({ block: "start", behavior: glide() });
    requestForm.querySelector("select").focus({ preventScroll: true });
  }

  function appointmentForm() {
    const choice = (name, values) => el("select", { name }, ...values.map((value) => el("option", { value }, value)));
    const reason = choice("reason", REASONS);
    const time = choice("time", TIMES);
    const days = DAYS.map((day) => el("input", { type: "checkbox", value: day, label: day }));
    const email = el("input", { type: "email", required: true, autocomplete: "email", placeholder: "you@example.com" });
    const node = el("form", {
      className: "bubble booking",
      onsubmit: (event) => {
        event.preventDefault();
        const picked = days.filter((box) => box.checked).map((box) => box.value);
        const card = el("div", { className: "bubble" }, requestCard(reason.value, picked, time.value, email.value.trim()));
        node.replaceWith(card);
        requestForm = null;
        card.scrollIntoView({ block: "start", behavior: glide() });
        card.firstChild.focus({ preventScroll: true });
      },
    },
    el("h3", {}, "Request an appointment"),
    el("p", {}, "Choose what the visit is for and when it suits you. The front desk replies with a time, and the visit is booked when you accept it."),
    el("label", {}, "Reason for the visit", reason),
    el("fieldset", {}, el("legend", {}, "Days that suit you"),
      el("div", { className: "days" }, ...days.map((box) => el("label", {}, box, box.value.slice(0, 3))))),
    el("label", {}, "Time of day", time),
    el("label", {}, "Your email", email),
    el("button", { type: "submit" }, "Show the request"),
    el("p", { className: "small" }, "This is a demo: nothing is sent, and your email does not leave this page. For a dental emergency, call the studio when it opens: it keeps same-day emergency slots every weekday morning."));
    return node;
  }

  function requestCard(reason, days, time, email) {
    return el("div", { className: "ticket", tabIndex: -1 },
      el("p", { className: "stamp" }, "Not sent"),
      el("h3", {}, "The request the front desk would get"),
      el("dl", {},
        el("dt", {}, "Reason"), el("dd", {}, reason),
        el("dt", {}, "Days"), el("dd", {}, days.length ? days.join(", ") : "Any weekday"),
        el("dt", {}, "Time of day"), el("dd", {}, time),
        el("dt", {}, "Reply to"), el("dd", {}, email)),
      el("p", {}, "In a real practice this goes to the front desk, which answers within 1 working day."));
  }

  // ---------------------------------------------------------------- the patient page beside the chat

  // ``main`` are the sentences to scroll to, ``all`` every sentence of this page that the answer used.
  async function openArticle(slug, main, from, all = main) {
    if (from && !page.contains(from)) articleOpener = from;
    if (panel.hidden) open(from);
    const mine = ++articleRequest;
    let data;
    try {
      const response = await fetch(url(`api/articles/${encodeURIComponent(slug)}`), { headers: deskHeader() });
      if (!response.ok) throw new Error(String(response.status));
      data = await response.json();
    } catch {
      if (mine !== articleRequest) return;
      bubble(el("p", {}, "The page could not be loaded. Try again."));
      log.scrollTop = log.scrollHeight;
      return;
    }
    if (mine !== articleRequest || panel.hidden) return;
    const body = el("div", { className: "body" });
    body.innerHTML = data.html; // rendered and escaped by the server from the practice's own patient pages
    const within = (span, ranges) => ranges.some(([from_, to]) => +span.dataset.s >= from_ && +span.dataset.e <= to);
    const sentences = [...body.querySelectorAll("[data-s]")];
    const marked = sentences.filter((span) => within(span, all));
    marked.forEach((span, i) => {
      span.classList.add("mark");
      span.style.animationDelay = `${150 + i * 120}ms`;
    });
    const title = el("h2", { tabIndex: -1 }, data.title);
    const scroll = el("div", { className: "scroll", tabIndex: 0, role: "region", label: "Page text" },
      title,
      data.answered ? el("p", { className: "note" }, `${words.written} on ${longDate(data.answered)}.`) : null,
      marked.length ? el("p", { className: "note" }, `The answer used the marked sentence${marked.length === 1 ? "" : "s"}.`) : null,
      body,
      data.answered || business ? null : el("p", { className: "own" }, el("a", { href: url(`help/${slug}`), target: "_blank", rel: "noopener" }, "Open this page on its own")));
    fillPage(data.title, data.category, "Close the page", scroll);
    if (from) title.focus({ preventScroll: true });
    const target = sentences.find((span) => within(span, main));
    const aim = () => { if (target) scroll.scrollTop = Math.max(0, target.offsetTop - scroll.clientHeight * 0.4); };
    aim();
    // The column is still growing to its full width, and the lines break differently until it is there.
    panel.addEventListener("transitionend", aim, { once: true });
  }

  function fillPage(name, kind, closeLabel, content) {
    page.replaceChildren(
      el("header", {}, iconButton(closeLabel, wide.matches ? CLOSE : BACK, closeArticle), el("p", {}, kind)),
      content);
    page.setAttribute("aria-label", name);
    page.hidden = false;
    panel.classList.add("with-article");
    cover();
  }

  function closeArticle() {
    articleRequest += 1;
    if (page.hidden) return;
    const hadFocus = page.contains(root.activeElement);
    page.hidden = true;
    page.replaceChildren();
    panel.classList.remove("with-article");
    cover();
    if (hadFocus) (articleOpener && articleOpener.isConnected ? articleOpener : input).focus({ preventScroll: true });
    articleOpener = null;
  }

  // ---------------------------------------------------------------- the owner's side: answering what the pages did not

  const deskHeader = () => (desk ? { "x-desk": desk } : {});
  const longDate = (day) => new Date(`${day}T00:00:00Z`).toLocaleDateString("en-US", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

  function useDesk(id) {
    if (desk !== (id || null)) drafts.clear(); // another list numbers its questions from 1 again
    desk = id || null;
    ownerBar.hidden = !desk;
  }

  function ownerButton(reply) {
    if (!reply.asked) return null;
    return el("div", { className: "as-owner" },
      el("p", {}, "This is a demo, so you can also play the owner. Write the answer once and the chat gives it to the next patient."),
      el("button", { type: "button", onclick: (event) => openOwner(event.currentTarget) }, "Answer it as the owner"));
  }

  async function openOwner(from) {
    if (from && !page.contains(from)) articleOpener = from;
    if (panel.hidden) open(from);
    const mine = ++articleRequest;
    let questions;
    try {
      const response = await fetch(url("api/desk"), { headers: deskHeader() });
      if (!response.ok) throw new Error(String(response.status));
      ({ questions } = await response.json());
    } catch {
      if (mine !== articleRequest) return;
      bubble(el("p", {}, "The owner’s side could not be loaded. Try again."));
      log.scrollTop = log.scrollHeight;
      return;
    }
    if (mine !== articleRequest || panel.hidden) return;
    const newest = [...questions].reverse();
    const title = el("h2", { tabIndex: -1 }, "Owner’s side");
    fillPage("Owner’s side", "What the practice sees", "Close the owner’s side",
      el("div", { className: "scroll owner", tabIndex: 0, role: "region", label: "Questions for the owner" },
        title,
        el("p", { className: "note" }, "In this demo you play both sides. In a real practice only the owner sees this, after signing in."),
        ...newest.filter((q) => !q.answer).map(questionCard),
        ...newest.filter((q) => q.answer).map(questionCard),
        questions.length ? null : el("p", { className: "empty" }, "No questions here. Ask the chat something the patient pages do not cover, for example whether the practice repairs dentures."),
        el("p", { className: "note" }, "Only you see this list. It is erased 30 minutes after you last use it.")));
    if (from) title.focus({ preventScroll: true });
  }

  function questionCard(item) {
    const draft = drafts.get(item.id) || item;
    const question = el("textarea", { rows: 2, value: draft.question });
    const answer = el("textarea", { rows: 4, value: draft.answer });
    const wrong = el("p", { className: "wrong", role: "alert" });
    const publish = el("button", { type: "submit" }, item.answer ? "Save the change" : "Publish the answer");
    const card = el("form", {
      className: "case",
      oninput: () => drafts.set(item.id, { question: question.value, answer: answer.value }),
      onsubmit: async (event) => {
        event.preventDefault();
        wrong.textContent = "";
        publish.disabled = true;
        try {
          const saved = await saveAnswer(item.id, question.value, answer.value);
          drafts.delete(item.id);
          const fresher = questionCard(saved);
          card.replaceWith(fresher);
          fresher.querySelector(".next").focus({ preventScroll: true });
          fresher.scrollIntoView({ block: "nearest", behavior: glide() });
        } catch (error) {
          wrong.textContent = error.message;
          publish.disabled = false;
        }
      },
    },
    item.answer ? el("p", { className: "stamp" }, "Published") : null,
    el("h3", {}, item.answer ? "The chat knows this now" : "A patient is waiting for this"),
    item.before ? el("p", { className: "earlier" }, `Asked before it: ${item.before}`) : null,
    el("label", {}, "Question", question),
    el("p", { className: "hint" }, "Patients see it as the title of your answer. Take out names and other personal details."),
    el("label", {}, "Your answer", answer),
    wrong,
    el("div", { className: "acts" },
      item.answer ? el("button", { type: "button", className: "next", onclick: () => askAsNext(item.question) }, "Ask it as the next patient") : null,
      publish));
    return card;
  }

  async function saveAnswer(id, question, answer) {
    let response, data;
    try {
      response = await fetch(url("api/desk"), {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ desk: desk || "", id, question, answer }),
      });
      data = await response.json();
    } catch {
      throw new Error("The answer was not saved. Check your connection and publish it again.");
    }
    if (!response.ok) throw new Error(data.message);
    return data;
  }

  // A new conversation: the next patient has not seen what this one asked.
  function askAsNext(question) {
    if (waiting) return;
    restart();
    if (!mouse.matches) log.focus({ preventScroll: true }); // the keyboard would cover the answer
    ask(question);
  }

  // ---------------------------------------------------------------- keeping the chat over a reload

  function save() {
    try {
      sessionStorage.setItem(STORE, JSON.stringify({ conversation, desk, messages: messages.slice(-20) }));
    } catch { /* storage is switched off: the chat works, it only does not survive a reload */ }
  }

  function restore() {
    try {
      const saved = JSON.parse(sessionStorage.getItem(STORE));
      if (!saved) return;
      useDesk(saved.desk);
      ({ conversation, messages } = saved);
      for (const { question, reply } of messages) {
        log.append(el("p", { className: "asked" }, question));
        show(question, reply);
      }
    } catch {
      conversation = null;
      messages = [];
      log.replaceChildren();
    }
  }

  restore();
  document.body.append(host);
  if (business) open();
  window.helpdesk = { open, close, ask, request: appointment, article: (slug, from) => openArticle(slug, [], from) };
})();
