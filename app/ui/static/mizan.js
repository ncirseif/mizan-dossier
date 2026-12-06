// Small progressive enhancements — owner: D. The app must still work without JS.
(function () {
  // Projector mode applied as early as possible (class on <html>, so every rem scales)
  try { if (localStorage.getItem("mizan-big") === "1") document.documentElement.classList.add("big"); } catch (e) { /* storage blocked */ }
  document.documentElement.classList.add("has-js");
})();

document.addEventListener("DOMContentLoaded", () => {
  // Disable submit buttons after the click (UX only: the server already prevents double effects).
  // Deferred: a button disabled during the submit event is dropped from the form data (name="action").
  document.querySelectorAll("form").forEach((f) => {
    f.addEventListener("submit", (e) => {
      const clicked = e.submitter;   // the button that sent the form shows a spinner (same width), the others just disable
      setTimeout(() => f.querySelectorAll("button[type=submit]").forEach((b) => {
        b.disabled = true;
        if (b === clicked || (!clicked && f.querySelectorAll("button[type=submit]").length === 1)) b.dataset.busy = "1";
      }), 0);
    });
  });

  // Clickable table rows (each row also has a real link for keyboard / no-JS use)
  document.querySelectorAll("tr[data-href]").forEach((tr) => {
    tr.addEventListener("click", (e) => {
      if (e.target.closest("a, button, input, textarea, summary")) return;
      window.location = tr.dataset.href;
    });
  });

  // Mobile menu: a disclosure button opens the header panel as a drawer. Without JS the panel simply stays open.
  const toggle = document.getElementById("nav-toggle");
  const menu = document.getElementById("site-menu");
  if (toggle && menu) {
    const mq = window.matchMedia("(max-width: 1023px)");
    const text = toggle.querySelector(".nav-toggle-text");
    const setOpen = (open, restoreFocus) => {
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      document.documentElement.classList.toggle("menu-open", open);
      if (text) text.textContent = open ? toggle.dataset.labelClose : toggle.dataset.labelOpen;
      if (open) { const first = Array.from(menu.querySelectorAll("a, button")).find((el) => el.getClientRects().length); if (first) first.focus(); }
      else if (restoreFocus) toggle.focus();
    };
    toggle.hidden = false;
    toggle.addEventListener("click", () => setOpen(toggle.getAttribute("aria-expanded") !== "true", false));
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && toggle.getAttribute("aria-expanded") === "true") { e.preventDefault(); setOpen(false, true); }
    });
    document.addEventListener("click", (e) => {
      if (toggle.getAttribute("aria-expanded") === "true" && !menu.contains(e.target) && !toggle.contains(e.target)) setOpen(false, false);
    });
    // Leaving the menu with Tab closes it (focus never ends up hidden behind the drawer)
    menu.addEventListener("focusout", (e) => {
      if (mq.matches && toggle.getAttribute("aria-expanded") === "true" && e.relatedTarget && !menu.contains(e.relatedTarget) && e.relatedTarget !== toggle) setOpen(false, false);
    });
    // An in-page link (#proposal, #proof…) does not load a new page: close the drawer so the target is visible
    menu.querySelectorAll('a[href^="#"]').forEach((a) => a.addEventListener("click", () => { if (mq.matches) setOpen(false, false); }));
    const onChange = () => { if (!mq.matches) setOpen(false, false); };
    if (mq.addEventListener) mq.addEventListener("change", onChange); else mq.addListener(onChange);
  }

  // Projector mode toggle (A+)
  const big = document.getElementById("toggle-big");
  if (big) {
    big.hidden = false;
    const sync = () => big.setAttribute("aria-pressed", document.documentElement.classList.contains("big") ? "true" : "false");
    sync();
    big.addEventListener("click", () => {
      document.documentElement.classList.toggle("big");
      try { localStorage.setItem("mizan-big", document.documentElement.classList.contains("big") ? "1" : "0"); } catch (e) { /* ignore */ }
      sync();
    });
  }

  // Language links keep the current selection (?line=, ?doc=)
  document.querySelectorAll(".lang a").forEach((a) => {
    const p = new URLSearchParams(window.location.search);
    p.set("lang", new URL(a.href).searchParams.get("lang"));
    a.href = "?" + p.toString() + window.location.hash;
  });

  // Camera button: opens the phone camera on the hidden capture input, the file list stays for PDFs/CSV
  document.querySelectorAll("[data-camera-for]").forEach((btn) => {
    const input = document.getElementById(btn.dataset.cameraFor);
    if (input) btn.addEventListener("click", () => input.click());
  });
  // Show chosen file names (mobile browsers often hide them)
  document.querySelectorAll("input[type=file][data-list]").forEach((input) => {
    const out = document.getElementById(input.dataset.list);
    input.addEventListener("change", () => {
      if (!out) return;
      const names = [];
      document.querySelectorAll(`input[type=file][data-list="${input.dataset.list}"]`).forEach((i) => {
        Array.from(i.files).forEach((f) => names.push(f.name));
      });
      // Display only: the files themselves stay in the native inputs and are sent by the form as before
      out.replaceChildren();
      if (!names.length) return;
      const count = document.createElement("li");
      count.className = "file-count";
      count.textContent = names.length === 1 ? (out.dataset.one || "1") : (out.dataset.many || "{n}").replace("{n}", names.length);
      out.appendChild(count);
      names.forEach((n) => {
        const li = document.createElement("li");
        li.className = "file-chip";
        const ico = document.createElement("span");
        ico.className = "ico ico-paperclip";
        ico.setAttribute("aria-hidden", "true");
        const txt = document.createElement("span");
        txt.textContent = n;
        li.append(ico, txt);
        out.appendChild(li);
      });
    });
  });

  // Document previews load one after the other: each opening is audited, and parallel openings raced on the
  // audit chain (UNIQUE events.seq -> 500). Without JS the <noscript> twins load them directly.
  const previews = Array.from(document.querySelectorAll("iframe[data-src], img[data-src]"));
  (function next() {
    const el = previews.shift();
    if (!el) return;
    let done = false;
    const go = () => { if (!done) { done = true; next(); } };
    el.addEventListener("load", go, { once: true });
    el.addEventListener("error", go, { once: true });
    setTimeout(go, 4000);
    el.src = el.dataset.src;
  })();

  // Alerts: the leading symbol becomes an icon chip, and each alert can be dismissed (it stays in the page without JS)
  const closeLabel = { fr: "Fermer", ar: "إغلاق", en: "Close" }[(document.documentElement.lang || "fr").slice(0, 2)] || "Fermer";
  document.querySelectorAll(".flash").forEach((fl) => {
    const first = fl.firstChild;
    if (first && first.nodeType === 3) {
      const m = first.nodeValue.match(/^\s*([✓⚠↻])\s*/);
      if (m) {
        first.nodeValue = first.nodeValue.slice(m[0].length);
        const ico = document.createElement("span");
        ico.className = "flash-ico";
        ico.setAttribute("aria-hidden", "true");
        ico.textContent = m[1];
        const text = document.createElement("span");
        text.className = "flash-text";
        while (fl.firstChild) text.appendChild(fl.firstChild);
        fl.append(ico, text);
      }
    }
    const x = document.createElement("button");
    x.type = "button";
    x.className = "flash-close";
    x.setAttribute("aria-label", closeLabel);
    x.textContent = "×";
    x.addEventListener("click", () => {
      fl.classList.add("is-leaving");
      fl.addEventListener("animationend", () => fl.remove(), { once: true });
      setTimeout(() => fl.remove(), 400);
    });
    fl.appendChild(x);
  });

  // Surfaces rise in as they enter the viewport (not while the page auto-refreshes, not with reduced motion)
  const calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!calm && document.body.dataset.autorefresh !== "1" && "IntersectionObserver" in window) {
    const targets = document.querySelectorAll(
      "#main .scoreboard, #main .recon, #main .evidence, #main #proposal, #main .decide-grid > .side-col > .card," +
      " #main section[aria-labelledby='t-trace'], #main .review-grid > .card, #main .sheet, #main .progress-band," +
      " #main .client-grid .card, #main .client-case-grid > .stack > .card, #main .flow-single .card, #main .how-fold");
    document.documentElement.classList.add("mz-motion");
    let firstScreen = 0;
    const io = new IntersectionObserver((entries) => {
      entries.forEach((en) => {
        if (!en.isIntersecting) return;
        io.unobserve(en.target);
        if (en.boundingClientRect.top < window.innerHeight && firstScreen < 4) en.target.classList.add("d" + firstScreen++);
        en.target.classList.add("is-in");
      });
    }, { rootMargin: "0px 0px -40px 0px" });
    targets.forEach((t) => { t.classList.add("mz-reveal"); io.observe(t); });
    // an in-page jump (#proposal, #proof) must never land on an invisible surface
    window.addEventListener("hashchange", () => targets.forEach((t) => t.classList.add("is-in")));
    setTimeout(() => targets.forEach((t) => { if (t.getBoundingClientRect().top < window.innerHeight) t.classList.add("is-in"); }), 1200);
  }

  // Auto-refresh while the agent is analyzing (do not reload while the user is typing)
  if (document.body.dataset.autorefresh === "1") {
    setTimeout(function again() {
      const a = document.activeElement;
      if (a && (a.tagName === "TEXTAREA" || a.tagName === "INPUT") && a.value) return setTimeout(again, 2000);
      window.location.reload();
    }, 2000);
  }
});
