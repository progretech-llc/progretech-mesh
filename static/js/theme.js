/* Resolve the saved preference before the first paint; storage may be unavailable. */
(() => {
  "use strict";
  const key = "mesh-theme";
  const root = document.documentElement;
  const media = window.matchMedia ? window.matchMedia("(prefers-color-scheme: light)") : null;
  let preference;
  try { preference = window.localStorage.getItem(key); } catch (_) { /* Private storage is optional. */ }
  if (preference !== "light" && preference !== "dark") preference = "system";
  let button;

  function apply() {
    const theme = preference === "system" ? (media?.matches ? "light" : "dark") : preference;
    root.dataset.theme = theme;
    root.style.colorScheme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "light" ? "#f3f6fa" : "#0b0d10");
    document.querySelector('meta[name="color-scheme"]')?.setAttribute("content", theme);
    if (button) {
      button.textContent = theme === "light" ? "Dark mode" : "Light mode";
      button.setAttribute("aria-label", `Switch to ${theme === "light" ? "dark" : "light"} mode`);
      button.setAttribute("aria-pressed", String(theme === "light"));
      button.title = `Current theme: ${theme}. Switch to ${theme === "light" ? "dark" : "light"} mode.`;
    }
  }

  function attach() {
    if (document.querySelector(".mesh-theme-toggle")) return;
    button = document.createElement("button");
    button.type = "button";
    button.className = "mesh-theme-toggle ghost-btn";
    button.addEventListener("click", () => {
      preference = root.dataset.theme === "light" ? "dark" : "light";
      try { window.localStorage.setItem(key, preference); } catch (_) { /* Keep working for this page. */ }
      apply();
    });
    const target = document.querySelector(".top-actions") || document.querySelector(".topbar nav") ||
      document.querySelector(".topbar") || document.querySelector(".login-brand") || document.querySelector("header");
    if (target) target.appendChild(button);
    else { button.classList.add("mesh-theme-floating"); document.body.appendChild(button); }
    apply();
  }

  apply();
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", attach, {once: true});
  else attach();
  media?.addEventListener?.("change", () => { if (preference === "system") apply(); });
  window.addEventListener("storage", (event) => {
    if (event.key !== key && event.key !== null) return;
    preference = ["dark", "light"].includes(event.newValue) ? event.newValue : "system";
    apply();
  });
})();
