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

  document.addEventListener("click", (event) => {
    const ask = event.target.closest("[data-ask]");
    if (ask) return chat.ask(ask.dataset.ask, ask);
    const open = event.target.closest("[data-open]");
    if (open) return chat.open(open);
    const request = event.target.closest("[data-request]");
    if (request) return chat.request(request);
    const link = event.target.closest("a[data-article]");
    if (link && !event.ctrlKey && !event.metaKey && !event.shiftKey && event.button === 0) {
      event.preventDefault();
      chat.article(link.dataset.article, link);
    }
  });

  // Measured results appear only after a run against the real model.
  fetch("/api/results").then((r) => r.json()).then((d) => {
    if (!d.measured) return;
    const box = document.getElementById("results");
    const h = document.createElement("h3");
    h.textContent = `Measured on ${d.date} with ${d.questions} questions`;
    const p = document.createElement("p");
    p.textContent = `${d.correct} of ${d.questions} were handled correctly, ${d.wrong} were not. `
      + `The expected answers were written down before the run. ${d.read_by} then read every answer.`;
    box.append(h, p);
    box.hidden = false;
  }).catch(() => {});
})();
