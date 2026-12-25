// Connects the page to the chat: the stops on the floor plan and the example questions are sent to it,
// patient page links open inside it, and the appointment buttons open the request form.
(() => {
  "use strict";
  const chat = window.helpdesk;
  const plan = document.getElementById("plan");

  // Pointing at a stop lights its room on the plan, and pointing at a room lights its stop.
  function point(room) {
    plan.querySelectorAll("[data-room]").forEach((el) => el.classList.toggle("lit", el.dataset.room === room));
  }
  plan.querySelectorAll("[data-room]").forEach((el) => {
    el.addEventListener("pointerenter", () => point(el.dataset.room));
    el.addEventListener("pointerleave", () => point(null));
  });
  plan.querySelectorAll("button[data-room]").forEach((button) => {
    button.addEventListener("focus", () => point(button.dataset.room));
    button.addEventListener("blur", () => point(null));
  });
  plan.querySelectorAll("svg [data-room]").forEach((el) => {
    const button = plan.querySelector(`button[data-room="${el.dataset.room}"]`);
    el.addEventListener("click", () => button.click());
  });

  // Each group in the list of pages carries the mark of the room where its questions come up, drawn from the plan itself.
  const rooms = { "Booking and visits": "waiting", "Prices and payment": "desk", Treatments: "treatment", "At the studio": "entrance" };
  document.querySelectorAll(".index h3").forEach((head) => {
    const mark = plan.querySelector(`svg [data-room="${rooms[head.textContent.trim()]}"] .mark`);
    if (!mark) return;
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", mark.getAttribute("d"));
    svg.setAttribute("aria-hidden", "true");
    svg.append(path);
    head.prepend(svg);
    const box = path.getBBox();
    const side = Math.max(box.width, box.height) + 8;
    svg.setAttribute("viewBox", `${box.x + box.width / 2 - side / 2} ${box.y + box.height / 2 - side / 2} ${side} ${side}`);
  });

  // A page that a stop on the route quotes carries that stop's number in the list of pages.
  const quoted = new Map();
  plan.querySelectorAll("button[data-slug]").forEach((button) => {
    quoted.set(button.dataset.slug, [...(quoted.get(button.dataset.slug) || []), button.querySelector("b").textContent]);
  });
  quoted.forEach((stops, slug) => {
    const link = document.querySelector(`.index a[data-article="${slug}"]`);
    if (!link) return;
    const said = document.createElement("span");
    said.className = "vh";
    said.textContent = stops.length > 1 ? `, stops ${stops.join(" and ")} on the route` : `, stop ${stops[0]} on the route`;
    link.append(said);
    const marks = document.createElement("span");
    marks.className = "on-route";
    marks.setAttribute("aria-hidden", "true");
    stops.forEach((n) => {
      const b = document.createElement("b");
      b.textContent = n;
      marks.append(b);
    });
    link.after(marks);
  });

  document.addEventListener("click", (event) => {
    const ask = event.target.closest("[data-ask]");
    if (ask) return chat.ask(ask.dataset.ask, ask);
    const open = event.target.closest("button[data-open]"); // the open chat carries data-open too
    if (open) return chat.open(open);
    const request = event.target.closest("[data-request]");
    if (request) return chat.request(request);
    const link = event.target.closest("a[data-article]");
    if (link && !event.ctrlKey && !event.metaKey && !event.shiftKey && event.button === 0) {
      event.preventDefault();
      chat.article(link.dataset.article, link);
    }
  });

  // Only one way into the chat shows at a time. Where the hero or the closing band is in view,
  // its own button is enough. Elsewhere the header button shows when the header is on screen, and the
  // floating button only when it is not.
  const host = document.getElementById("helpdesk");
  const top = document.querySelector(".top .primary");
  if (host && "IntersectionObserver" in window) {
    const seen = new Set();
    const note = (entries) => {
      entries.forEach((entry) => (entry.isIntersecting ? seen.add(entry.target) : seen.delete(entry.target)));
      host.classList.toggle("quiet", seen.size > 0);
      if (top) top.classList.toggle("off", [...seen].some((el) => el !== top));
    };
    // The sticky header covers the top of the screen, so a section only counts once it shows below it.
    const below = new IntersectionObserver(note, { rootMargin: "-120px 0px 0px 0px" });
    document.querySelectorAll(".hero, .closing").forEach((el) => below.observe(el));
    if (top) new IntersectionObserver(note).observe(top);
  } else if (top) {
    top.classList.remove("off");
  }

  // Measured results appear only after a run against the real model.
  fetch("/api/results").then((r) => r.json()).then((d) => {
    if (!d.measured) return;
    const box = document.getElementById("results");
    const add = (parent, tag, name, text) => {
      const node = document.createElement(tag);
      if (name) node.className = name;
      if (text) node.textContent = text;
      parent.append(node);
      return node;
    };
    const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
    const when = new Date(`${d.date}T12:00:00`);
    const day = Number.isNaN(when.getTime()) ? d.date : when.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
    const split = Number.isInteger(d.answered_wrong) && Number.isInteger(d.refused_wrong);
    add(box, "p", "score", `${d.correct} of ${d.questions}`);
    const note = add(box, "div", "note");
    add(note, "h3", "", "questions handled correctly");
    add(note, "p", "", split
      ? `Measured on ${day}. The ${count(d.wrong, "miss", "misses")}: ${count(d.answered_wrong, "wrong answer", "wrong answers")} and `
        + `${count(d.refused_wrong, "refusal", "refusals")} where the pages do have the answer.`
      : `Measured on ${day}. ${d.wrong} were not handled correctly.`);
    add(note, "p", "", `The expected answers were written down before the run. ${d.read_by} then read every answer.`);
    const kinds = [["hit", d.answered_right], ["no", d.refused_right], ["miss", d.wrong]];
    if (split && kinds.every(([, n]) => Number.isInteger(n) && n >= 0) && kinds.reduce((sum, [, n]) => sum + n, 0) === d.questions) {
      const tally = add(box, "div", "tally");
      tally.setAttribute("aria-hidden", "true");
      kinds.forEach(([kind, n]) => { for (let i = 0; i < n; i += 1) add(tally, "i", kind); });
      const key = add(box, "ul", "key");
      [
        ["hit", `${d.answered_right} answered from the pages`],
        ["no", `${d.refused_right} correctly turned down`],
        ["miss", count(d.wrong, "miss", "misses")],
      ].forEach(([kind, text]) => {
        const row = add(key, "li");
        add(row, "i", kind);
        row.append(text);
      });
    }
    // Every question of the run and the answer it got, misses first, for anyone who wants to check the count.
    const rows = Array.isArray(d.rows) ? d.rows : [];
    if (rows.length) {
      const all = add(box, "details", "all");
      const summary = add(all, "summary");
      add(summary, "span", "", `Read all ${count(rows.length, "question", "questions")} and the answers`);
      add(all, "p", "", "Each answer as the chat gave it, with the pages it used. When an answer used more than one page, a number points to the page each sentence came from.");
      const dot = (row) => (/_wrong$/.test(row.verdict) ? "miss" : row.verdict === "refused_right" ? "no" : "hit");
      const sets = [
        ["miss", (n) => `The ${count(n, "miss", "misses")}`, "misses"],
        ["hit", (n) => `${n} answered from the pages`, "answered"],
        ["no", (n) => `${n} correctly turned down`, "refused"],
      ].map(([kind, title, id]) => [kind, title(rows.filter((row) => dot(row) === kind).length), id])
        .filter(([kind]) => rows.some((row) => dot(row) === kind));
      // One link per group, so the answered questions are a click away and not 30 rows down.
      const jump = add(all, "ul", "jump");
      sets.forEach(([kind, title, id]) => {
        const link = add(add(jump, "li"), "a");
        link.href = `#answers-${id}`;
        add(link, "i", kind);
        link.append(title);
      });
      sets.forEach(([kind, title, id]) => {
        const these = rows.filter((row) => dot(row) === kind);
        const group = add(all, "div", "group");
        group.id = `answers-${id}`;
        const head = add(group, "h4");
        add(head, "i", kind);
        head.append(title);
        const list = add(group, "ol", "rows");
        these.forEach((row) => {
          const item = add(list, "li");
          add(item, "p", "q", String(row.question || ""));
          const said = add(item, "p", "a");
          // With one page behind the answer, a 1 after every sentence says nothing; the page is named below.
          const single = (row.sources || []).length === 1;
          (row.parts || []).forEach((part, i) => {
            // A bare "No." keeps its sentence on the same line, and a blank line between sentences becomes a line break.
            let text = String(part.text || "").replace(/\n{2,}/g, "\n");
            if (!i) text = text.replace(/^(Yes|No)\.\s*\n+/, "$1. ");
            const cites = single ? [] : part.cites || [];
            // The last word and its numbers stay on one line, so a number never wraps on its own.
            const last = cites.length ? /(\S+)$/.exec(text) : null;
            said.append(last ? text.slice(0, last.index) : text);
            const tail = last ? add(said, "span", "tail", last[1]) : said;
            cites.forEach((n) => add(tail, "b", "", String(n)));
          });
          if ((row.sources || []).length) {
            const used = add(item, "p", "used");
            if (single) used.append("From the page");
            row.sources.forEach((source) => {
              const link = add(used, "a");
              link.href = `/help/${encodeURIComponent(source.slug)}`;
              link.dataset.article = source.slug;
              if (!single) add(link, "b", "", String(source.n));
              link.append(String(source.title || source.slug));
            });
          }
          // In the chat, a turn-down never ends there: it comes with the form that passes the question on.
          if (/^refused/.test(String(row.verdict || ""))) add(item, "p", "next", "In the chat, this reply comes with the front desk form.");
          if (row.note) {
            const why = add(item, "p", "why");
            add(why, "strong", "", "Why it counts as a miss. ");
            why.append(String(row.note));
          }
        });
      });
      const shut = add(all, "button", "shut", "Close the list");
      shut.type = "button";
      shut.addEventListener("click", () => {
        all.open = false;
        summary.focus({ preventScroll: true });
        summary.scrollIntoView({ block: "center" });
      });
    }
    box.hidden = false;
  }).catch(() => {});
})();
