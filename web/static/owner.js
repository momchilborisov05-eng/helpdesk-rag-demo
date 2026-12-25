// The owner's page: what customers asked in the chat without getting an answer, and the owner's answers.
// Customers wrote the questions, so every text goes into the page as text and never as HTML.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const slips = new Map(); // question id -> { node, seen, busy() }
  const MAX_QUESTION = 500;
  const MAX_ANSWER = 600;

  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props)) {
      if (name in node) node[name] = value;
      else node.setAttribute(name, value);
    }
    node.append(...children.filter((c) => c !== null && c !== ""));
    return node;
  }

  async function call(path, data) {
    const options = data === undefined ? {} : {
      method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(data),
    };
    let reply;
    let body = {};
    try {
      reply = await fetch(`/api/owner/${path}`, { ...options, credentials: "same-origin", cache: "no-store" });
      body = await reply.json();
    } catch {
      if (!reply) return { ok: false, message: "There is no connection. What you wrote is still here, so please try again." };
    }
    if (reply.status === 401 && body.error === "signed_out") {
      lock($("desk").hidden ? "" : "You were signed out. Please sign in again. What you wrote is kept."); // not on the first visit
    }
    return { ok: reply.ok, message: body.message || "Something went wrong. Please try again.", ...body };
  }

  // Signing in and out

  function lock(why = "") {
    $("desk").hidden = true;
    $("door").hidden = false;
    $("door-note").textContent = why;
    $("password").focus();
  }

  $("sign-in").addEventListener("submit", async (event) => {
    event.preventDefault();
    const field = $("password");
    if (!field.value) {
      $("door-note").textContent = "Please write the password.";
      field.focus();
      return;
    }
    const button = event.target.querySelector("button");
    button.disabled = true;
    const reply = await call("login", { password: field.value });
    button.disabled = false;
    if (!reply.ok) {
      $("door-note").textContent = reply.message;
      field.select();
      return;
    }
    field.value = "";
    if (await refresh()) $("count").focus();
  });

  $("sign-out").addEventListener("click", async () => {
    const reply = await call("logout", {});
    if (!reply.ok) return say(reply.message);
    for (const { node } of slips.values()) node.remove();
    slips.clear();
    lock();
  });

  // The list

  const say = (text) => { $("news").textContent = text; };
  const many = (n, one, more) => (n === 1 ? one : more.replace("#", n));
  const MAIL = {
    ok: "New questions also go to your email.",
    failing: "The last email could not be sent. All the questions are on this page, and the chat will try the email again.",
    off: "Email is not set up, so new questions appear only on this page.",
  };

  async function refresh() {
    const reply = await call("questions");
    if (!reply.ok) {
      if (!$("desk").hidden) say(reply.message);
      else if ($("door").hidden) lock(reply.message);
      return false;
    }
    $("door").hidden = true;
    $("desk").hidden = false;
    $("company").textContent = reply.company;
    $("mail").textContent = MAIL[reply.mail] || "";
    $("mail").classList.toggle("wrong", reply.mail === "failing");
    draw(reply.questions);
    return true;
  }

  function draw(questions) {
    const ids = new Set(questions.map((q) => q.id));
    for (const [id, slip] of slips) if (!ids.has(id)) { slip.node.remove(); slips.delete(id); }
    const places = { waiting: null, answered: null };
    for (const q of questions) {
      const seen = JSON.stringify(q);
      let slip = slips.get(q.id);
      if (!slip || (slip.seen !== seen && !slip.busy())) {
        const fresh = q.answered ? answeredSlip(q) : waitingSlip(q);
        slip?.node.remove();
        slip = { ...fresh, seen };
        slips.set(q.id, slip);
      }
      const list = q.answered ? "answered" : "waiting";
      const next = places[list] ? places[list].nextSibling : $(list).firstChild;
      if (next !== slip.node) $(list).insertBefore(slip.node, next); // a node that stays put keeps the focus in it
      places[list] = slip.node;
    }
    const open = questions.filter((q) => !q.answered).length;
    $("count").textContent = open
      ? many(open, "1 question waits for your answer", "# questions wait for your answer")
      : "No question waits for you";
    document.title = open ? `(${open}) Questions from your chat` : "Questions from your chat";
    $("none-answered").hidden = open < questions.length;
  }

  function day(iso) {
    const date = new Date(`${iso}T12:00:00`);
    return Number.isNaN(date.getTime()) ? iso
      : date.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  }

  function facts(q) {
    const list = el("ul", { className: "facts" });
    if (q.before) list.append(el("li", {}, `Asked right after: ${q.before}`));
    list.append(el("li", {}, q.times > 1 ? `Asked ${q.times} times, last on ${day(q.asked)}` : `Asked on ${day(q.asked)}`));
    for (const c of q.contacts) {
      const body = q.answered ? `Hello,\n\nYou asked: ${q.question}\n\n${q.answer}\n` : `Hello,\n\nYou asked: ${q.question}\n\n`;
      const link = el("a", { href: `mailto:${encodeURIComponent(c.email)}?subject=${encodeURIComponent("Your question")}&body=${encodeURIComponent(body)}` }, c.email);
      list.append(el("li", { className: "person" }, link, q.answered ? " left this address. Click it to send your answer." : " waits for a reply by email"));
    }
    return list;
  }

  let count = 0;
  function answerForm(q, { cancel }) {
    const n = ++count;
    const question = el("input", { id: `q${n}`, type: "text", value: q.question, maxLength: MAX_QUESTION });
    const answer = el("textarea", { id: `a${n}`, value: q.answer, maxLength: MAX_ANSWER, rows: 4, "aria-describedby": `l${n} w${n}` });
    const left = el("p", { id: `l${n}`, className: "left" });
    const wrong = el("p", { id: `w${n}`, className: "wrong", role: "alert" });
    const reword = el("div", { hidden: !cancel }, el("label", { htmlFor: `q${n}` }, "The question, as your chat will show it"), question);
    const open = el("button", { type: "button", className: "quiet", hidden: Boolean(cancel) }, "Reword the question");
    const send = el("button", { className: "main" }, "Publish");
    const measure = () => { left.textContent = `${MAX_ANSWER - answer.value.length} characters left`; };
    measure();
    answer.addEventListener("input", measure);
    open.addEventListener("click", () => { reword.hidden = false; open.hidden = true; question.focus(); });
    const row = el("div", { className: "row" }, send, open);
    if (cancel) row.append(el("button", { type: "button", className: "quiet", onclick: cancel }, "Cancel"));
    const form = el("form", { noValidate: true }, reword, el("label", { htmlFor: `a${n}` }, "Your answer"), answer, left, wrong, row);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      send.disabled = true;
      const reply = await call("publish", { id: q.id, question: question.value, answer: answer.value });
      send.disabled = false;
      wrong.textContent = reply.ok ? "" : reply.message;
      if (!reply.ok) return (reword.hidden || question.value.trim() ? answer : question).focus();
      const people = q.contacts.length;
      slips.get(q.id).busy = () => false;
      await settled(people
        ? `Published. ${many(people, "One customer left", "# customers left")} an address: click it below to send the answer.`
        : "Published. Your chat uses this answer from now on.");
    });
    const busy = () => question.value !== q.question || answer.value !== q.answer;
    return { form, busy, answer };
  }

  async function settled(news) {
    if (await refresh()) {
      say(news);
      $("count").focus();
    }
  }

  // "Delete" asks once more in its own place, because the question does not come back.
  function deleteButton(q) {
    const box = el("div", { className: "row delete" });
    const first = el("button", { type: "button", className: "quiet" }, "Delete");
    const sure = el("button", { type: "button", className: "danger" }, "Yes, delete");
    const keep = el("button", { type: "button", className: "quiet" }, "Keep");
    const ask = el("p", {}, q.contacts.length ? "Delete this question and the addresses with it?" : "Delete this question?");
    first.addEventListener("click", () => { box.replaceChildren(ask, sure, keep); keep.focus(); });
    keep.addEventListener("click", () => { box.replaceChildren(first); first.focus(); });
    sure.addEventListener("click", async () => {
      sure.disabled = true;
      const reply = await call("delete", { id: q.id });
      sure.disabled = false;
      if (reply.ok || reply.error === "gone") await settled("Deleted.");
      else say(reply.message);
    });
    box.append(first);
    return box;
  }

  function waitingSlip(q) {
    const { form, busy } = answerForm(q, {});
    form.querySelector(".row").append(deleteButton(q));
    return { node: el("article", { className: "slip" }, el("h2", {}, q.question), facts(q), form), busy };
  }

  function answeredSlip(q) {
    const change = el("button", { type: "button", className: "quiet" }, "Change");
    const back = el("button", { type: "button", className: "quiet" }, "Take back");
    const row = el("div", { className: "row" }, change, back, deleteButton(q));
    const text = el("p", { className: "answer" }, q.answer);
    const node = el("article", { className: "slip done" }, el("h3", {}, q.question), text,
      el("p", { className: "left" }, `Published on ${day(q.answered)}`), facts(q), row);
    let form = null;
    change.addEventListener("click", () => {
      form = answerForm(q, { cancel: () => { form.form.replaceWith(row); form = null; change.focus(); } });
      row.replaceWith(form.form);
      form.answer.focus();
    });
    back.addEventListener("click", async () => {
      back.disabled = true;
      const reply = await call("unpublish", { id: q.id });
      back.disabled = false;
      if (reply.ok) await settled("Taken back. Your chat no longer uses this answer.");
      else say(reply.message);
    });
    return { node, busy: () => Boolean(form?.busy()) };
  }

  document.addEventListener("visibilitychange", () => { if (!document.hidden && !$("desk").hidden) refresh(); });
  refresh();
})();
