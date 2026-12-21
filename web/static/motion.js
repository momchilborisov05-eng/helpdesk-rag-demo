// Turns the scroll story on before the first paint, so the page does not jump when it starts.
// People who ask for less motion, and very short screens, keep the static page.
// If scroll.js has not started the story by the time the page has loaded, the static page comes back.
(() => {
  const root = document.documentElement;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const roomy = "(min-width: 1000px) and (min-height: 600px), (max-width: 999.98px) and (min-height: 520px)";
  if (!matchMedia(roomy).matches) return;
  root.classList.add("story");
  addEventListener("load", () => {
    if (!window.storyReady) root.classList.remove("story");
  });
})();
