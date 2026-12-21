// The home page's scroll story. When the plan comes into view it builds itself: walls, names, furniture, stops.
// Scrolling then walks a camera along the patient route, one question per room.
// It runs only when motion.js set html.story, and it puts the static page back if anything fails.
(() => {
  "use strict";
  const root = document.documentElement;
  if (!root.classList.contains("story")) return;

  const { gsap, ScrollTrigger, Lenis } = window;
  const plan = document.getElementById("plan");
  const svg = plan && plan.querySelector(".drawing svg");
  const made = [];
  const reverts = [];
  let lenis = null;
  const tick = (time) => lenis && lenis.raf(time * 1000);

  const undo = () => {
    try {
      ScrollTrigger.getAll().forEach((trigger) => trigger.kill());
      gsap.ticker.remove(tick);
      gsap.globalTimeline.getChildren().forEach((tween) => tween.kill());
      if (lenis) lenis.destroy();
      gsap.set(svg.querySelectorAll("*"), { clearProps: "all" });
      svg.setAttribute("viewBox", "0 0 1000 600");
    } catch (error) {
      // Nothing more to put back: the static page works without the story.
    }
    made.forEach((el) => el.remove());
    reverts.forEach((revert) => revert());
    root.classList.remove("story");
  };

  if (!gsap || !ScrollTrigger || !Lenis || !svg) {
    undo();
    return;
  }
  try {
    tell();
    window.storyReady = true;
  } catch (error) {
    undo();
  }

  function tell() {
    gsap.registerPlugin(ScrollTrigger);
    const stage = plan.closest(".stage");
    const hero = stage.parentElement;
    const pitch = stage.querySelector(".pitch");
    const drawing = plan.querySelector(".drawing");
    const hint = plan.querySelector(".hint");
    const stops = plan.querySelector(".stops");
    const bar = document.querySelector(".demo-bar");
    const buttons = [...stops.querySelectorAll("button[data-room]")];
    const order = buttons.map((button) => button.dataset.room);
    const marked = [...plan.querySelectorAll("[data-room]")];
    // Wide screens pin the whole stage; narrow ones pin only the plan under the pitch.
    const desk = () => getComputedStyle(stage).position === "sticky";
    const narrow = window.matchMedia("(max-width: 999.98px)");

    // The pinned parts sit right under the demo bar and the name bar, whatever their heights.
    const head = document.querySelector(".top");
    // Rounded down, so the bars overlap by a fraction of a pixel instead of leaving a gap the page shows through.
    const setFrame = () => {
      root.style.setProperty("--bar", `${Math.floor(bar.getBoundingClientRect().height)}px`);
      root.style.setProperty("--nav", `${Math.floor(head.getBoundingClientRect().height)}px`);
    };
    setFrame();

    // Geometry of the plan, in drawing units.
    const rooms = order.map((room) => svg.querySelector(`g[data-room="${room}"] > .floor`).getBBox());
    const pins = order.map((room) => svg.querySelector(`.pins [data-room="${room}"]`));
    // Rooms whose question no page answers stay untinted when the route ends.
    const uncovered = buttons.filter((button) => button.dataset.gap).map((button) => svg.querySelector(`g[data-room="${button.dataset.room}"]`));
    uncovered.forEach((room) => room.classList.add("uncovered"));
    reverts.push(() => uncovered.forEach((room) => room.classList.remove("uncovered")));
    // Dash offsets here run between 1 and 0, so every tween of one sets autoRound: false; GSAP would otherwise snap them to whole pixels.
    const reveal = svg.querySelector(".reveal");
    const length = reveal.getTotalLength();
    let furthest = 0;
    const reach = pins.map((pin) => {
      const circle = pin.querySelector("circle");
      const cx = Number(circle.getAttribute("cx"));
      const cy = Number(circle.getAttribute("cy"));
      let best = 0;
      let closest = Infinity;
      for (let at = 0; at <= length; at += 3) {
        const point = reveal.getPointAtLength(at);
        const distance = (point.x - cx) ** 2 + (point.y - cy) ** 2;
        if (distance < closest) {
          closest = distance;
          best = at;
        }
      }
      furthest = Math.max(furthest, best / length);
      return furthest;
    });

    // One path per wall, so the walls can draw one after another.
    const wall = svg.querySelector(".walls");
    const walls = wall.getAttribute("d").split(/(?=M)/).map((d) => {
      const path = document.createElementNS(wall.namespaceURI, "path");
      path.setAttribute("class", "walls");
      path.setAttribute("pathLength", "1");
      path.setAttribute("d", d.trim());
      wall.before(path);
      return path;
    });
    wall.remove();
    reverts.push(() => {
      walls[0].before(wall);
      walls.forEach((path) => path.remove());
    });

    // A caption for every stop, and one for the end of the route.
    const make = (tag, name, text) => {
      const el = document.createElement(tag);
      if (name) el.className = name;
      if (text) el.textContent = text;
      return el;
    };
    // A word with a hyphen stays whole, so a question never breaks at "X-".
    const say = (text) => {
      const el = make("span", "what");
      text.split(" ").forEach((word, i) => {
        if (i) el.append(" ");
        el.append(word.includes("-") ? make("span", "whole", word) : word);
      });
      return el;
    };
    // Under each question, the sentence the patient page gives for it, marked the way the chat marks a source.
    // A stop the pages do not answer says so instead, in a dashed box with nothing marked.
    const source = (button) => {
      if (button.dataset.gap) {
        const gap = make("div", "says gap");
        gap.append(
          make("p", "", button.dataset.gap),
          make("p", "from", "When no page covers a question, the chat says so and offers to send it to the front desk."),
        );
        return [gap];
      }
      const lines = (button.dataset.says || "").split("|").filter(Boolean);
      if (!lines.length) return [];
      const says = make("div", "says");
      const text = make("p");
      lines.forEach((line, i) => {
        // Two sentences, two marks, with an en space between them. A margin would repeat on every line a mark wraps onto.
        if (i) text.append("\u2002");
        text.append(make("mark", "", line));
      });
      const from = make("p", "from", "From the page ");
      const link = make("a", "", button.dataset.page);
      link.href = `/help/${button.dataset.slug}`;
      link.dataset.article = button.dataset.slug;
      from.append(link);
      says.append(text, from);
      return [says];
    };
    const scenes = buttons.map((button) => {
      const scene = make("div", "scene");
      const where = make("span", "where");
      where.append(make("b", "", button.querySelector("b").textContent), button.querySelector("span").textContent);
      const go = make("button", "go", "Ask this question");
      go.type = "button";
      go.dataset.ask = button.dataset.ask;
      go.setAttribute("aria-label", `Ask this question: ${button.dataset.ask}`);
      scene.append(where, say(button.dataset.ask), ...source(button), go);
      return scene;
    });
    const finale = make("div", "scene finale");
    const open = make("button", "primary", "Open the chat");
    open.type = "button";
    open.dataset.open = "";
    // The payoff of the walk: how many stops the pages answered, and where the rest went.
    const gaps = buttons.map((button, i) => (button.dataset.gap ? i + 1 : 0)).filter(Boolean);
    const covered = buttons.length - gaps.length;
    const rest = gaps.length === 1 ? `Stop ${gaps[0]} goes to the front desk.` : gaps.length ? `Stops ${gaps.join(", ")} go to the front desk.` : "";
    const tally = make("p", "tally", `The pages answer ${covered} of the ${buttons.length} stops. ${rest}`.trim());
    finale.append(make("span", "where", "End of the route"), make("span", "what", "Anything else on your mind?"), tally, open);
    plan.append(...scenes, finale);
    made.push(...scenes, finale);
    const said = hint.textContent;
    hint.textContent = "Scroll to walk the route, one question per room.";
    if (buttons.some((button) => button.dataset.gap)) {
      const key = make("span", "key", "Dashed: no patient page covers it.");
      key.prepend(document.createElement("i"));
      hint.append(key);
    }
    reverts.push(() => {
      hint.textContent = said;
    });

    // The camera is the drawing's viewBox, fitted to the shape of the box it is shown in.
    const whole = { x: 0, y: 0, width: 1000, height: 600 };
    const aspect = () => {
      const box = svg.getBoundingClientRect();
      return box.width / Math.max(box.height, 1);
    };
    // Keeps a frame of this size inside the outer walls, or at least on the sheet, along one axis.
    const hold = (from, size, full) => {
      if (size <= full - 32) return Math.max(16, Math.min(from, full - 16 - size));
      if (size <= full + 24) return Math.max(-12, Math.min(from, full + 12 - size));
      return from;
    };
    const fit = (area, room) => {
      const a = aspect();
      const pad = room ? (desk() ? 60 : 36) : 12;
      const padY = room && desk() ? 40 : pad;
      const least = room ? (desk() ? 600 : 360) : 0;
      const w = Math.max(area.width + pad * 2, (area.height + padY * 2) * a, least);
      const h = w / a;
      let x = area.x + area.width / 2 - w / 2;
      let y = area.y + area.height / 2 - h / 2;
      // A room shot stays inside the outer walls where it can, so no frame is half empty.
      if (room) {
        x = hold(x, w, whole.width);
        y = hold(y, h, whole.height);
      } else if (narrow.matches) {
        // On a narrow screen the whole plan sits at the top of its box, and the words below follow it up.
        y = area.y - pad;
      }
      return { x, y, w, h };
    };
    const shot = (area, room) => ({
      x: () => fit(area, room).x,
      y: () => fit(area, room).y,
      w: () => fit(area, room).w,
      h: () => fit(area, room).h,
    });
    const cam = fit(whole, false);
    // Closer in, the lines and names would grow with the zoom. They grow only up to a set size on screen instead.
    let wide = svg.getBoundingClientRect().width;
    let full = cam.w;
    let weights = "";
    // How far the rail can move up to wait right under the hint, before the walk starts.
    const tuck = () => {
      const space = narrow.matches ? Math.max(0, stops.offsetTop - hint.offsetTop - hint.offsetHeight - 16) : 0;
      plan.style.setProperty("--tuck", `${space}px`);
      // The same for the end of the route, whose words are shorter than the longest room's.
      const close = narrow.matches ? Math.max(0, stops.offsetTop - finale.offsetTop - finale.offsetHeight - 16) : 0;
      plan.style.setProperty("--close", `${close}px`);
    };
    let lifted = "";
    const spots = pins.map((pin) => {
      const circle = pin.querySelector("circle");
      return [Number(circle.getAttribute("cx")), Number(circle.getAttribute("cy"))];
    });
    const film = () => {
      svg.setAttribute("viewBox", [cam.x, cam.y, cam.w, cam.h].map((n) => n.toFixed(1)).join(" "));
      // Screen pixels per drawing unit now and on the whole plan. Walls stop at 6.5px and names at 24px, or at their size on the whole plan if that is bigger.
      const scale = wide / cam.w;
      const base = wide / full;
      const k = Math.min(1, Math.max(6.5, 7 * base) / (7 * scale));
      const t = Math.min(1, Math.max(24, 30 * base) / (30 * scale));
      const set = `${k.toFixed(3)} ${t.toFixed(3)}`;
      if (set !== weights) {
        weights = set;
        svg.style.setProperty("--k", k.toFixed(3));
        svg.style.setProperty("--t", t.toFixed(3));
      }
      // A stop number the frame would cut in half steps out of the shot.
      const edge = 24 * k;
      pins.forEach((pin, i) => {
        const [cx, cy] = spots[i];
        const near = Math.min(cx - cam.x, cam.x + cam.w - cx, cy - cam.y, cam.y + cam.h - cy);
        pin.classList.toggle("cut", near < edge + 6 && near > -edge - 3);
      });
      // What stays empty under the building, in screen pixels: the words and the rail move up by this much.
      const blank = narrow.matches ? Math.max(0, Math.round(((cam.y + cam.h - whole.height - 12) / cam.h) * drawing.clientHeight)) : 0;
      // Once the walk is over and the whole plan comes back, the group moves down by half of that, into the middle of the screen.
      const sink = tl.time() > at ? Math.round(blank / 2) : 0;
      if (`${blank} ${sink}` === lifted) return;
      lifted = `${blank} ${sink}`;
      plan.style.setProperty("--lift", `${blank}px`);
      plan.style.setProperty("--sink", `${sink}px`);
      plan.classList.toggle("lifted", blank > 0);
    };

    // The scrubbed story: one stop per room, each with its own line drawing, then the whole plan again.
    const marks = order.map((room) => svg.querySelector(`g[data-room="${room}"] > .mark`));
    reverts.push(() => {
      plan.classList.remove("drawn", "walking", "before", "lifted", "ended");
      pins.forEach((pin) => pin.classList.remove("cut", "past"));
      plan.style.removeProperty("--lift");
      plan.style.removeProperty("--tuck");
      plan.style.removeProperty("--close");
      plan.style.removeProperty("--sink");
      svg.style.removeProperty("--k");
      svg.style.removeProperty("--t");
    });
    gsap.set(pins, { transformOrigin: "50% 50%" });
    gsap.set(stops, { "--walked": 0 });
    const tl = gsap.timeline({ paused: true, defaults: { ease: "power2.inOut", duration: 1 } });
    const walkAt = 0.4;
    let at = walkAt;
    const sceneAt = [];
    order.forEach((room, i) => {
      if (i === 0) tl.fromTo(cam, shot(whole, false), shot(rooms[i], true), at);
      else tl.to(cam, shot(rooms[i], true), at);
      tl.to(reveal, { autoRound: false, strokeDashoffset: 1 - reach[i], ease: "power1.inOut" }, at).to(stops, { "--walked": i / (order.length - 1) }, at);
      if (marks[i]) tl.to(marks[i], { autoRound: false, strokeDashoffset: 0, duration: 0.6, ease: "power1.inOut" }, at + 0.5);
      sceneAt.push(at + 0.5);
      at += 1.7;
    });
    tl.to(cam, { ...shot(whole, false), duration: 1.2 }, at).to(reveal, { autoRound: false, strokeDashoffset: 0, duration: 1.2 }, at);
    const finaleAt = at + 0.6;
    tl.to({}, { duration: 1.6 }, at + 1.2);

    let now = null;
    let walking = false;
    let ready = false;
    const sync = (again) => {
      const t = tl.time();
      // Close on one room, the plan gets a frame and shows only that room's name.
      const close = t > walkAt + 0.1 && t < finaleAt - 0.2;
      if (close !== walking) {
        walking = close;
        plan.classList.toggle("walking", close);
      }
      let s = -1;
      sceneAt.forEach((start, i) => {
        if (t >= start) s = i;
      });
      if (t >= finaleAt) s = order.length;
      if (s === now && again !== true) return;
      now = s;
      pitch.classList.toggle("off", s >= 0);
      hint.classList.toggle("off", s >= 0);
      plan.classList.toggle("before", s < 0);
      plan.classList.toggle("ended", s === order.length);
      scenes.forEach((scene, i) => scene.classList.toggle("on", i === s));
      finale.classList.toggle("on", s === order.length);
      // Once the plan is drawn, the entrance is lit as the place to start.
      const lit = s < 0 && ready ? 0 : s;
      marked.forEach((el) => el.classList.toggle("here", el.dataset.room === order[lit]));
      buttons.forEach((button, i) => button.classList.toggle("past", i < s));
      pins.forEach((pin, i) => pin.classList.toggle("past", i < s));
    };
    tl.eventCallback("onUpdate", () => {
      film();
      sync();
    });
    film();
    sync();
    tuck();

    const top = (el) => el.getBoundingClientRect().top + window.scrollY;
    const gap = () => parseFloat(getComputedStyle(plan).marginTop) || 0;
    const stick = () => parseFloat(getComputedStyle(desk() ? stage : plan).top) || bar.offsetHeight;
    const walk = ScrollTrigger.create({
      animation: tl,
      scrub: 0.5,
      invalidateOnRefresh: true,
      start: () => (desk() ? top(hero) : top(stage) + pitch.offsetHeight + gap()) - stick(),
      end: () =>
        (desk() ? top(hero) + hero.offsetHeight - stage.offsetHeight : top(stage) + stage.offsetHeight - plan.offsetHeight) -
        stick(),
    });
    ScrollTrigger.addEventListener("refresh", () => {
      wide = svg.getBoundingClientRect().width || wide;
      full = fit(whole, false).w;
      weights = "";
      if (tl.time() <= walkAt) Object.assign(cam, fit(whole, false));
      tuck();
      film();
    });

    // In the story the numbered stops are the way around it: each one scrolls to its room.
    buttons.forEach((button, i) => {
      const jump = (event) => {
        event.stopPropagation();
        const to = walk.start + (walk.end - walk.start) * ((sceneAt[i] + 0.7) / tl.duration());
        if (lenis) lenis.scrollTo(to);
        else window.scrollTo(0, to);
      };
      button.setAttribute("aria-label", `Go to stop ${i + 1}, ${button.querySelector("span").textContent}`);
      button.addEventListener("click", jump);
      reverts.push(() => {
        button.removeAttribute("aria-label");
        button.removeEventListener("click", jump);
      });
    });

    // Further down, the four steps draw their rules as they come into view.
    document.querySelectorAll(".how .steps li").forEach((li, i) => {
      gsap.fromTo(
        li,
        { "--drawn": 0 },
        {
          "--drawn": 1,
          ease: "none",
          scrollTrigger: { trigger: li, start: `top ${92 - i * 5}%`, end: `top ${62 - i * 5}%`, scrub: 0.5 },
        },
      );
    });

    // In the closing band the same route draws itself once more, while the band scrolls in.
    const veil = document.querySelector(".closing .veil");
    if (veil) {
      gsap.fromTo(
        veil,
        { strokeDashoffset: 1 },
        {
          strokeDashoffset: 0,
          autoRound: false,
          ease: "none",
          // Done once the band's top is near the top of the screen, so a reader who jumps here sees the whole route; clamp() keeps the end inside the page.
          scrollTrigger: { trigger: veil.closest(".closing"), start: "top 80%", end: "clamp(top 20%)", scrub: 0.5 },
        },
      );
      reverts.push(() => gsap.set(veil, { clearProps: "all" }));
    }

    // The page also changes shape when the chat opens beside it or the measured results arrive.
    const main = document.getElementById("main");
    const frame = new ResizeObserver(() => {
      setFrame();
      ScrollTrigger.refresh();
    });
    frame.observe(bar);
    frame.observe(head);
    frame.observe(drawing);
    frame.observe(main);
    document.fonts.ready.then(() => ScrollTrigger.refresh());

    // When the plan comes into view it builds itself: outer walls, inner walls, room names, furniture, then the six stops.
    const [outer, ...inner] = walls;
    const intro = gsap
      .timeline({
        paused: true,
        onComplete: () => {
          gsap.set(walls, { strokeDasharray: "none", strokeLinecap: "square" });
          ready = true;
          sync(true);
        },
      })
      .to(outer, { autoRound: false, strokeDashoffset: 0, duration: 0.9, ease: "power2.inOut" })
      .to(inner, { autoRound: false, strokeDashoffset: 0, duration: 0.4, stagger: 0.05, ease: "power1.out" }, "-=0.2")
      .call(() => plan.classList.add("drawn"), null, "-=0.5")
      .to(svg.querySelectorAll(".staff, .things"), { opacity: 1, duration: 0.4, stagger: 0.04, ease: "none" }, "-=0.5")
      .fromTo(pins, { opacity: 0, scale: 0.4 }, { opacity: 1, scale: 1, duration: 0.35, stagger: 0.08, ease: "back.out(2)" }, "-=0.3");
    ScrollTrigger.create({ trigger: drawing, start: "top 90%", once: true, onEnter: () => intro.play() });

    // Smooth wheel scrolling, kept in step with the story. The chat keeps its own scrolling.
    lenis = new Lenis({
      autoRaf: false,
      anchors: true,
      allowNestedScroll: true,
      prevent: (node) => node.id === "helpdesk",
    });
    lenis.on("scroll", ScrollTrigger.update);
    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);

    // The skip link still moves keyboard focus to the page while Lenis scrolls there.
    document.querySelector(".skip").addEventListener("click", () => {
      main.tabIndex = -1;
      main.focus({ preventScroll: true });
    });
  }
})();
