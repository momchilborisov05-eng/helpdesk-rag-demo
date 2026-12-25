// The chat on a company's own website: <script src="https://chat.example.com/embed.js" defer></script>
// Only the button is drawn here. The chat is a page of its own in a frame, made on the first click.
(() => {
  "use strict";
  const SETTINGS = __SETTINGS__;
  if (window.helpdeskEmbed) return;
  window.helpdeskEmbed = true;
  const page = new URL("embed", document.currentScript.src);

  // A constructed stylesheet needs no 'unsafe-inline' from the website, and !important here beats the website's own CSS.
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(`
    :host { all: initial !important; display: block !important; }
    [hidden] { display: none !important; }
    .launcher, .panel { position: fixed; right: 20px; bottom: 20px; z-index: 2147483000; box-sizing: border-box; }
    .launcher { margin: 0; max-width: calc(100vw - 40px); padding: 13px 22px; border: 0; border-radius: 999px;
      background: ${SETTINGS.colour}; color: #fff; font: 650 16px/1.5 "Segoe UI", system-ui, sans-serif;
      cursor: pointer; box-shadow: 0 8px 20px rgb(0 0 0 / .22); }
    .launcher:focus-visible { outline: 3px solid ${SETTINGS.colour}; outline-offset: 3px; }
    .panel { width: min(400px, 100vw - 40px); height: min(640px, 100vh - 40px); height: min(640px, 100dvh - 40px);
      overflow: hidden; background: #fff; border-radius: 14px;
      box-shadow: 0 0 0 1px rgb(0 0 0 / .2), 0 18px 50px rgb(0 0 0 / .28); }
    iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; }
    .loading { visibility: hidden; }
    .wait { height: 100%; box-sizing: border-box; padding: 24px; display: grid; place-content: center; justify-items: center;
      gap: 16px; text-align: center; color: #222; font: 16px/1.5 "Segoe UI", system-ui, sans-serif; }
    .wait p { margin: 0; }
    .wait button { min-height: 44px; padding: 8px 20px; border: 1px solid #767676; border-radius: 999px; background: #fff;
      color: #222; font: inherit; cursor: pointer; }
    .wait button:focus-visible { outline: 3px solid ${SETTINGS.colour}; outline-offset: 2px; }
    @media (max-width: 599.98px) {
      .panel { inset: 0; width: 100%; height: 100vh; height: 100dvh; border-radius: 0; }
    }
    @media (prefers-reduced-motion: no-preference) {
      .panel { animation: rise .2s ease-out; }
      @keyframes rise { from { opacity: 0; transform: translateY(12px); } }
    }`);

  const host = document.createElement("helpdesk-chat");
  const root = host.attachShadow({ mode: "open" });
  root.adoptedStyleSheets = [sheet];
  const launcher = document.createElement("button");
  launcher.type = "button";
  launcher.className = "launcher";
  launcher.textContent = SETTINGS.button;
  launcher.setAttribute("aria-expanded", "false");
  launcher.addEventListener("click", open);
  const panel = document.createElement("div");
  panel.className = "panel";
  panel.hidden = true;
  // Shown until the chat says that it is ready. Its own Close button is inside the frame, which may stay empty.
  const wait = document.createElement("div");
  wait.className = "wait";
  const news = document.createElement("p");
  news.setAttribute("role", "status");
  const leave = document.createElement("button");
  leave.type = "button";
  leave.textContent = "Close";
  leave.addEventListener("click", close);
  wait.append(news, leave);
  panel.append(wait);
  root.append(launcher, panel);

  let frame = null;
  let ready = false;
  let timer = 0;

  const enter = () => {
    frame.focus();
    frame.contentWindow.postMessage({ helpdesk: "open" }, page.origin);
  };

  function show(open) {
    panel.hidden = !open;
    launcher.hidden = open;
    launcher.setAttribute("aria-expanded", String(open));
  }

  function open() {
    show(true);
    if (ready) return enter();
    if (frame) frame.remove(); // the last try did not finish
    frame = document.createElement("iframe");
    frame.title = `${SETTINGS.name} chat`;
    frame.className = "loading";
    frame.src = page.href;
    panel.append(frame);
    news.textContent = "Opening the chat";
    clearTimeout(timer);
    timer = setTimeout(() => { news.textContent = "The chat did not open. Please try again later."; }, 12_000);
    leave.focus();
  }

  function close() {
    show(false);
    launcher.focus();
  }

  panel.addEventListener("keydown", (event) => { if (event.key === "Escape") close(); });

  window.addEventListener("message", (event) => {
    if (!frame || event.origin !== page.origin || event.source !== frame.contentWindow) return;
    if (event.data && event.data.helpdesk === "close") close();
    if (event.data && event.data.helpdesk === "ready") {
      clearTimeout(timer);
      ready = true;
      wait.hidden = true;
      frame.className = "";
      if (!panel.hidden) enter();
    }
  });

  if (document.body) document.body.append(host);
  else document.addEventListener("DOMContentLoaded", () => document.body.append(host));
})();
