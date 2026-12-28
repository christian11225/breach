"use strict";

// Shared visual-theme bootstrap. The homepage stores a pending core-theme choice
// until login, then the game synchronizes it with the authenticated account.
(function () {
  const STORAGE_KEY = "breach.theme";
  const PENDING_KEY = "breach.pendingTheme";
  const CORE_THEMES = ["hacker", "fernanda"];
  const COSMETIC_THEMES = ["theme_amber", "theme_blue", "theme_violet"];
  const ALL_THEMES = CORE_THEMES.concat(COSMETIC_THEMES);
  let syncPromise = null;

  function validTheme(id) { return ALL_THEMES.includes(id); }
  function read(key) {
    try { return window.localStorage.getItem(key) || ""; } catch (e) { return ""; }
  }
  function write(key, value) {
    try { window.localStorage.setItem(key, value); } catch (e) {}
  }
  function remove(key) {
    try { window.localStorage.removeItem(key); } catch (e) {}
  }
  function storedTheme() {
    const id = read(STORAGE_KEY);
    return validTheme(id) ? id : "hacker";
  }
  function pendingTheme() {
    const id = read(PENDING_KEY);
    return validTheme(id) ? id : "";
  }
  function cssName(id) {
    return id.indexOf("theme_") === 0 ? id.slice(6) : id;
  }

  function applyTheme(id) {
    const theme = validTheme(id) ? id : "hacker";
    const name = cssName(theme);
    document.documentElement.dataset.theme = theme;
    document.documentElement.style.colorScheme = theme === "fernanda" ? "light" : "dark";
    if (document.body) {
      document.body.classList.remove("theme-hacker", "theme-fernanda", "theme-amber", "theme-blue", "theme-violet");
      if (name !== "hacker") document.body.classList.add("theme-" + name);
    }
    document.querySelectorAll("[data-theme-choice]").forEach(button => {
      const active = button.dataset.themeChoice === theme;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    });
    return theme;
  }

  function storeTheme(id) {
    const theme = validTheme(id) ? id : "hacker";
    write(STORAGE_KEY, theme);
    return applyTheme(theme);
  }

  async function syncPendingTheme() {
    if (syncPromise) return syncPromise;
    const requested = pendingTheme();
    if (!requested) return null;
    syncPromise = (async function () {
      try {
        const resp = await fetch("/api/theme", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ theme: requested }),
        });
        // Logged-out visitors keep the choice pending until after login.
        if (resp.status === 401) return null;
        let data = {};
        try { data = await resp.json(); } catch (e) {}
        if (!resp.ok) return null;
        if (data.ok === false) {
          if (pendingTheme() === requested) remove(PENDING_KEY);
          return data;
        }
        const saved = data.state && validTheme(data.state.theme) ? data.state.theme : requested;
        // A slower response must never overwrite a newer pending choice.
        if (pendingTheme() === requested) {
          write(STORAGE_KEY, saved);
          remove(PENDING_KEY);
          applyTheme(saved);
        }
        return data;
      } catch (e) {
        // A network failure must not discard the visitor's homepage choice.
        return null;
      }
    })();
    try { return await syncPromise; } finally {
      syncPromise = null;
      // If the visitor chose again while this request was in flight, sync the
      // newest choice now instead of leaving it pending until the next reload.
      if (pendingTheme() && pendingTheme() !== requested) await syncPendingTheme();
    }
  }

  function chooseLocalTheme(id) {
    if (!CORE_THEMES.includes(id)) return Promise.resolve(null);
    write(STORAGE_KEY, id);
    write(PENDING_KEY, id);
    applyTheme(id);
    return syncPendingTheme();
  }

  window.BreachTheme = {
    apply: applyTheme,
    store: storeTheme,
    pending: pendingTheme,
    sync: syncPendingTheme,
    choose: chooseLocalTheme,
    valid: validTheme,
    core: CORE_THEMES.slice(),
    cosmetic: COSMETIC_THEMES.slice(),
  };

  function init() {
    applyTheme(pendingTheme() || storedTheme());
    document.addEventListener("click", event => {
      const button = event.target.closest("[data-theme-choice]");
      if (!button) return;
      event.preventDefault();
      chooseLocalTheme(button.dataset.themeChoice);
    });
    const ready = function () {
      applyTheme(pendingTheme() || storedTheme());
      syncPendingTheme();
    };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready);
    else ready();
  }

  init();
})();
