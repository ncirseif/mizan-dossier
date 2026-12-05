// Small progressive enhancements — owner: D. The app must still work without JS.
document.addEventListener("DOMContentLoaded", () => {
  // Disable submit buttons after the first click (UX only: the server already prevents double effects)
  document.querySelectorAll("form").forEach((f) => {
    f.addEventListener("submit", () => {
      f.querySelectorAll("button[type=submit]").forEach((b) => { b.disabled = true; });
    });
  });
  // Clickable table rows
  document.querySelectorAll("tr[data-href]").forEach((tr) => {
    tr.addEventListener("click", () => { window.location = tr.dataset.href; });
  });
  // Projector mode
  const big = localStorage.getItem("mizan-big") === "1";
  if (big) document.body.classList.add("big");
  const t = document.getElementById("toggle-big");
  if (t) t.addEventListener("click", (e) => {
    e.preventDefault();
    document.body.classList.toggle("big");
    localStorage.setItem("mizan-big", document.body.classList.contains("big") ? "1" : "0");
  });
  // Auto-refresh while the agent is analyzing
  if (document.body.dataset.autorefresh === "1") setTimeout(() => window.location.reload(), 3000);
});
