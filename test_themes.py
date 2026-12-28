"""Regression tests for core/cosmetic visual themes and account persistence."""
import glob
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, ".")
os.environ["BREACH_DB"] = "/tmp/test_breach_themes.db"
os.environ["TURNSTILE_SECRET"] = ""
os.environ["COOKIE_SECURE"] = "0"
if os.path.exists("/tmp/test_breach_themes.db"):
    os.remove("/tmp/test_breach_themes.db")

from fastapi.testclient import TestClient
from app.main import app
from app import database as db
from app.game import content, engine, state as st

passed = failed = 0


def check(name, condition):
    global passed, failed
    if condition:
        passed += 1
        print(f"  ✓ {name}")
    else:
        failed += 1
        print(f"  ✗ FAIL: {name}")


def contrast_ratio(foreground, background):
    def luminance(color):
        channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
                  for value in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    first, second = luminance(foreground), luminance(background)
    return (max(first, second) + 0.05) / (min(first, second) + 0.05)


print("== theme registry and state migration ==")
check("two core themes are registered in order",
      list(content.CORE_THEMES) == ["hacker", "fernanda"]
      and all(item["core"] for item in content.CORE_THEMES.values()))
check("three cosmetic themes remain registered",
      list(content.COSMETIC_THEMES) == ["theme_amber", "theme_blue", "theme_violet"]
      and all(not item["core"] for item in content.COSMETIC_THEMES.values()))
check("cosmetic registry matches actual cosmetic loot",
      {item["id"] for item in content.COSMETICS if item["type"] == "theme"}
      == set(content.COSMETIC_THEMES))
check("new state defaults to Hacker without a version bump",
      st.default_state()["theme"] == "hacker" and st.STATE_VERSION == 3)

legacy = st.default_state()
del legacy["theme"]
legacy = st.migrate(legacy)
check("legacy save without a theme migrates to Hacker at version 3",
      legacy["theme"] == "hacker" and legacy["version"] == 3)
legacy = st.default_state()
legacy["cosmetics"] = ["theme_amber"]
del legacy["theme"]
check("owned cosmetics do not auto-activate on legacy migration",
      st.migrate(legacy)["theme"] == "hacker")
legacy["theme"] = "fernanda"
check("Fernanda preference survives migration", st.migrate(legacy)["theme"] == "fernanda")
legacy["theme"] = "theme_amber"
check("owned cosmetic preference survives migration",
      st.migrate(legacy)["theme"] == "theme_amber")
legacy["cosmetics"] = []
check("locked cosmetic preference falls back to Hacker",
      st.migrate(legacy)["theme"] == "hacker")
legacy["theme"] = "not-a-theme"
check("unknown saved theme falls back to Hacker", st.migrate(legacy)["theme"] == "hacker")
legacy["theme"] = ["fernanda"]
check("malformed saved theme falls back safely", st.migrate(legacy)["theme"] == "hacker")
legacy["theme"] = "theme_amber"
legacy["cosmetics"] = "invalid"
migrated = st.migrate(legacy)
check("malformed cosmetics are reset and cannot unlock a theme",
      migrated["cosmetics"] == [] and migrated["theme"] == "hacker")
check("public theme selector falls back safely for malformed state",
      engine.selected_theme({"theme": ["fernanda"], "cosmetics": []}) == "hacker")

print("== theme selection validation ==")
state = st.default_state()
result = engine.set_theme(state, "fernanda")
check("Fernanda can be selected", result == {"ok": True, "theme": "fernanda"} and state["theme"] == "fernanda")
result = engine.set_theme(state, "hacker")
check("Hacker can be restored", result["ok"] and state["theme"] == "hacker")
result = engine.set_theme(state, "unknown")
check("unknown theme is rejected without changing state",
      result["ok"] is False and state["theme"] == "hacker")
result = engine.set_theme(state, ["fernanda"])
check("malformed selection is rejected without an exception",
      result["ok"] is False and state["theme"] == "hacker")
result = engine.set_theme(state, "theme_amber")
check("locked cosmetic theme is rejected",
      result["ok"] is False and result["error"] == "Theme not unlocked." and state["theme"] == "hacker")
state["cosmetics"].append("theme_amber")
result = engine.set_theme(state, "theme_amber")
check("owned cosmetic theme can be selected explicitly",
      result["ok"] and state["theme"] == "theme_amber"
      and engine.selected_theme(state) == "theme_amber")
state["cosmetics"] = []
check("losing cosmetic ownership makes public selection fall back",
      engine.selected_theme(state) == "hacker")

print("== theme API and account persistence ==")
with TestClient(app) as client:
    user1 = db.create_user("themeuser1", "themepass123")
    user2 = db.create_user("themeuser2", "themepass123")

    response = client.get("/")
    check("public homepage exposes the theme chooser",
          response.status_code == 200 and b'data-theme-choice="fernanda"' in response.content)
    response = client.get("/login")
    check("login page loads the shared theme bootstrap",
          response.status_code == 200 and b'/static/js/theme.js' in response.content)
    response = client.get("/static/js/theme.js")
    check("shared theme script is publicly available",
          response.status_code == 200 and b"BreachTheme" in response.content)
    response = client.post("/api/theme", json={"theme": "fernanda"})
    check("logged-out theme save is unauthorized", response.status_code == 401)

    response = client.post("/api/login", json={"username": "themeuser1", "password": "themepass123"})
    check("theme test user can log in", response.status_code == 200 and response.json().get("ok"))
    response = client.get("/game")
    check("authenticated game page contains the Interface selector",
          response.status_code == 200 and b'id="theme-select"' in response.content)
    response = client.get("/api/state")
    check("fresh account exposes Hacker", response.json()["state"]["theme"] == "hacker")
    response = client.get("/api/content")
    themes = response.json().get("themes", [])
    check("content API exposes two core and three cosmetic themes",
          [item["id"] for item in themes]
          == ["hacker", "fernanda", "theme_amber", "theme_blue", "theme_violet"])
    check("content API marks core and cosmetic availability correctly",
          [item["core"] for item in themes] == [True, True, False, False, False])

    response = client.post("/api/theme", json={"theme": "fernanda"})
    payload = response.json()
    check("Fernanda API selection succeeds",
          response.status_code == 200 and payload.get("ok") is True
          and payload.get("theme") == "fernanda" and payload["state"]["theme"] == "fernanda")
    check("Fernanda selection is persisted in SQLite",
          db.load_game_state(user1["id"])["theme"] == "fernanda")
    check("Fernanda survives a fresh state request",
          client.get("/api/state").json()["state"]["theme"] == "fernanda")

    response = client.post("/api/theme", json={"theme": "theme_amber"})
    check("API rejects a locked cosmetic without changing Fernanda",
          response.json().get("ok") is False
          and response.json()["state"]["theme"] == "fernanda"
          and db.load_game_state(user1["id"])["theme"] == "fernanda")
    response = client.post("/api/theme", json={"theme": "unknown"})
    check("API rejects an unknown theme without changing state",
          response.json().get("ok") is False and response.json()["state"]["theme"] == "fernanda")
    response = client.post("/api/theme", json={"theme": ["fernanda"]})
    check("API rejects a malformed theme payload",
          response.status_code == 422
          and client.get("/api/state").json()["state"]["theme"] == "fernanda")

    raw = db.load_game_state(user1["id"])
    raw["cosmetics"].append("theme_amber")
    db.save_game_state(user1["id"], raw)
    response = client.post("/api/theme", json={"theme": "theme_amber"})
    check("API allows an owned cosmetic theme",
          response.json().get("ok") is True and response.json()["state"]["theme"] == "theme_amber"
          and db.load_game_state(user1["id"])["theme"] == "theme_amber")
    response = client.post("/api/theme", json={"theme": "hacker"})
    check("API can restore the default Hacker theme",
          response.json().get("ok") is True and response.json()["state"]["theme"] == "hacker")
    client.post("/api/theme", json={"theme": "fernanda"})

    client.post("/api/logout")
    response = client.post("/api/login", json={"username": "themeuser2", "password": "themepass123"})
    check("second account can log in independently", response.status_code == 200)
    check("second account starts with Hacker rather than inheriting the first account theme",
          client.get("/api/state").json()["state"]["theme"] == "hacker")
    client.post("/api/theme", json={"theme": "hacker"})
    check("writing the second account does not overwrite the first account preference",
          db.load_game_state(user1["id"])["theme"] == "fernanda"
          and db.load_game_state(user2["id"])["theme"] == "hacker")
    client.post("/api/logout")
    client.post("/api/login", json={"username": "themeuser1", "password": "themepass123"})
    check("first account preference survives logout and a new login",
          client.get("/api/state").json()["state"]["theme"] == "fernanda")

print("== frontend and documentation wiring ==")
pages = {path: Path(path).read_text(encoding="utf-8") for path in glob.glob("app/static/*.html")}
check("all eight HTML pages load the shared theme script exactly once",
      len(pages) == 8 and all(html.count('/static/js/theme.js') == 1 for html in pages.values()))
check("shared theme script is loaded in every document head",
      all(html.index('/static/js/theme.js') < html.index("</head>") for html in pages.values()))
css = Path("app/static/css/style.css").read_text(encoding="utf-8")
landing = pages["app/static/landing.html"]
check("homepage offers only the two core theme choices",
      re.findall(r'data-theme-choice="([^"]+)"', landing) == ["hacker", "fernanda"])
check("homepage preserves the tagline and uses theme-neutral game copy",
      "identify yourself, operator" in landing and "selectable visual themes" in landing)
check("homepage login is unique and appears before theme and game details",
      landing.count('href="/login"') == 1 and landing.index('id="hero-login"') < landing.index("theme-choice-panel")
      and landing.index("theme-choice-panel") < landing.index("// WHAT IS BREACH?"))
check("homepage hero and theme choices use a compact responsive layout",
      ".hero { text-align: center; padding: 3vh 0 2vh; }" in landing
      and ".hero-login" in landing and "@media (max-width: 480px)" in landing
      and "grid-template-columns: repeat(2, minmax(0, 1fr))" in css
      and "@media (max-width: 350px)" in css)
check("homepage primary link receives the filled primary-button styling",
      'class="btn primary block hero-login"' in landing and "\n.btn.primary {" in css
      and "button.btn.primary" not in css)
index = pages["app/static/index.html"]
check("game selector and help explain core and locked cosmetic themes",
      'id="theme-select"' in index and '<option value="hacker">' in index
      and '<option value="fernanda">' in index and "Interface themes:" in index
      and "stay locked until owned" in index)
theme_js = Path("app/static/js/theme.js").read_text(encoding="utf-8")
check("shared script has local and pending preference storage",
      'breach.theme' in theme_js and 'breach.pendingTheme' in theme_js
      and "localStorage" in theme_js and "pendingTheme" in theme_js)
check("shared script synchronizes pending choices and preserves them on logout",
      'fetch("/api/theme"' in theme_js and "resp.status === 401" in theme_js
      and "syncPendingTheme" in theme_js and "chooseLocalTheme" in theme_js
      and "pendingTheme() !== requested" in theme_js and "slower response" in theme_js)
check("shared script applies HTML data and body classes with Hacker fallback",
      "documentElement.dataset.theme" in theme_js and 'classList.add("theme-" + name)' in theme_js
      and 'return validTheme(id) ? id : "hacker"' in theme_js)

game_js = Path("app/static/js/game.js").read_text(encoding="utf-8")
check("puzzle instructions remain correct when theme colors change",
      all(phrase not in index + game_js for phrase in (
          "make all cells green", "make every cell green", "Green is manageable",
          "green cells are powered", "SOURCE is green"))
      and "Cell colors vary by interface theme" in index
      and "exact colors vary by interface theme" in index
      and "card colors identify the puzzle type" not in index
      and "All target cards and jump buttons use the same Targets color." in index
      and "Each screen has one fixed color" in index
      and "all cells must be shut" in game_js)
check("game uses the explicit picker, authenticated API and pending boot sync",
      "function renderThemePicker" in game_js and 'runAction("/api/theme"' in game_js
      and "window.BreachTheme.sync" in game_js and 'id="theme-select"' in index)
check("game has Fernanda puzzle colors and a theme-aware color helper",
      "const FERNANDA_PUZZLE_COLORS" in game_js and "function puzzleColor" in game_js
      and game_js.count("esc(puzzleColor(ptype))") >= 2)
check("automatic latest-cosmetic activation is removed",
      "latest unlocked theme activates automatically" not in game_js
      and "const latest = themes" not in game_js)

puzzle_palette = {
    "code_crack": ("#305d86", "#eaf4ff", "#6fa5d8"),
    "grid_breach": ("#2f6f57", "#e4f4eb", "#55a87e"),
    "signal_sequence": ("#8a3f60", "#f9dce7", "#c77da9"),
    "circuit_route": ("#8a4b24", "#fff1e5", "#dfa66f"),
    "logic_lock": ("#5d469c", "#f1edff", "#9b87d8"),
    "packet_path": ("#2f6068", "#e5f4f3", "#6fa8ad"),
}
screen_palette = {
    "targets": ("#2f6f57", "#e4f4eb", "#f2fbf5", "#d7efe0"),
    "puzzle": ("#305d86", "#eaf4ff", "#f5f9ff", "#dcefff"),
    "skills": ("#5d469c", "#f1edff", "#f8f5ff", "#e9e0ff"),
    "research": ("#8a4b24", "#fff1e5", "#fff8f1", "#ffe7d2"),
    "gear": ("#2f6068", "#e5f4f3", "#f2faf9", "#d7eeee"),
    "shop": ("#8a3f60", "#f9dce7", "#fdf0f5", "#f6d2e1"),
    "slots": ("#6f5412", "#fff7d6", "#fffdf4", "#fff3c4"),
    "operations": ("#305d86", "#eaf4ff", "#f5f9ff", "#dcefff"),
    "help": ("#4f6f2f", "#f1f8e8", "#f8fcf3", "#e5f2d5"),
}


def fernanda_rule(selector):
    start = css.index(selector)
    return css[start:css.index("}", start)]


check("original Hacker root palette remains the default",
      css.index("--bg: #0a0e0a;") < css.index('html[data-theme="fernanda"]')
      and "--green: #33ff66;" in css[:css.index('html[data-theme="fernanda"]')])
check("Fernanda defines a warm multicolor base and readable neutral text",
      all(marker in css for marker in (
          'html[data-theme="fernanda"]', "color-scheme: light", "--bg: #fbf7f2;",
          "--bg-panel: #fff7d6;", "--green: #2f6f57;", "--text: #3d3545;",
          "--text-dim: #625d6b;", "--panel-accent: #6f5412;",
          "rgba(199,125,169,0.14)")))
check("every Fernanda game screen has one fixed palette and matching active tab",
      all(f'html[data-theme="fernanda"] #tab-{name} {{' in css
          and f'--bg-panel: {panel}; --bg-panel2: {card};' in fernanda_rule(
              f'html[data-theme="fernanda"] #tab-{name} {{')
          and f'--panel-accent: {accent};' in fernanda_rule(
              f'html[data-theme="fernanda"] #tab-{name} {{')
          and f'--button-bg: {button};' in fernanda_rule(
              f'html[data-theme="fernanda"] #tab-{name} {{')
          and f'.tabs button[data-tab="{name}"].active' in css
          for name, (accent, panel, card, button) in screen_palette.items()))
check("Fernanda panels, cards and buttons inherit their screen palette",
      all(marker in css for marker in (
          "html[data-theme=\"fernanda\"] .panel {\n  background: var(--bg-panel);",
          "html[data-theme=\"fernanda\"] .card {\n  background: var(--bg-panel2);",
          "html[data-theme=\"fernanda\"] button.btn,\nhtml[data-theme=\"fernanda\"] .btn {\n  background: var(--button-bg);",
          "color: var(--button-accent);",
          "html[data-theme=\"fernanda\"] .tab-page .card .title")))
check("targets, jump buttons and homepage cards have no puzzle or positional color variation",
      "data-puzzle=" not in landing
      and "data-puzzle=\"' + esc(t.type)" not in game_js
      and "data-puzzle=\"' + esc(type)" not in game_js
      and all(marker not in css for marker in (
          ".target-jump-btn[data-type", ".game-cards .card[data-puzzle",
          "#targets-list .card[data-puzzle", ".target-group[data-puzzle"))
      and 'html[data-theme="fernanda"] .game-cards {' in css
      and 'html[data-theme="fernanda"] .target-jump-nav,' in css
      and 'data-action="filter-puzzle" data-puzzle=' in game_js)
check("all Fernanda resources share one golden surface and value color",
      "html[data-theme=\"fernanda\"] .res:nth-child" not in css
      and "--res-edge: #e3d28a;\n  --res-accent: #6f5412;\n  background: #fff7d6;" in css
      and "html[data-theme=\"fernanda\"] .res .value { color: var(--res-accent) !important; }" in css)
fernanda_css = css.split('html[data-theme="fernanda"] {', 1)[1]
check("Fernanda keeps sticker depth without positional color variation",
      "box-shadow: 0 4px 0 var(--panel-edge), 0 12px 24px rgba(61,53,69,0.07);" in css
      and "box-shadow: 0 3px 0 var(--card-edge);" in css
      and "box-shadow: 0 3px 0 var(--res-edge);" in css
      and all(marker not in fernanda_css for marker in (
          ".panel:nth-of-type", ".card:nth-child", ".res:nth-child",
          ".tabs button:nth-child", ".slots-bet-detail:nth-child", ".help-term:nth-child")))
check("Fernanda Slots details and help terms inherit their screen palette",
      "html[data-theme=\"fernanda\"] .slots-bet-detail { background: var(--bg-panel2); border-color: var(--card-edge); }" in css
      and "html[data-theme=\"fernanda\"] .help-term { background: var(--bg-panel2); border-color: var(--card-edge); }" in css
      and "html[data-theme=\"fernanda\"] .slot-reel:not(.spinning) .slot-symbol:nth-child(2)" in css)
check("Fernanda text on every screen, stats, buttons and signals meets 4.5:1 contrast",
      all(contrast_ratio(foreground, background) >= 4.5 for foreground, background in (
          ("#3d3545", "#fbf7f2"), ("#625d6b", "#fbf7f2"),
          ("#6f5412", "#fff7d6"), ("#625d6b", "#fff7d6"),
          ("#4c3b78", "#e9e0ff"), ("#8a4b24", "#ffe8d6"),
          ("#305d86", "#dcefff"), ("#6f5412", "#fff3c4"),
          ("#3d3545", "#c9b8f2"), ("#3d3545", "#f4c9a8"),
          ("#3d3545", "#b9d9f5"), ("#3d3545", "#f5df8e"),
          ("#8f3f56", "#ffe4e0"),
          *[pair for accent, panel, card, button in screen_palette.values()
            for pair in ((accent, panel), (accent, card), (accent, button),
                         ("#625d6b", panel), ("#625d6b", card))])))
fernanda_color_block = game_js.split("const FERNANDA_PUZZLE_COLORS = {", 1)[1].split("};", 1)[0]
check("Fernanda puzzle dots are distinct and meet 3:1 non-text contrast",
      len(set(re.findall(r'^  (?:code_crack|grid_breach|signal_sequence|circuit_route|logic_lock|packet_path): "(#[0-9a-f]{6})",$',
                         fernanda_color_block, re.MULTILINE))) == 6
      and all(contrast_ratio(accent, "#ffffff") >= 3.0
              for accent, _, _ in puzzle_palette.values())
      and all(f'{name}: "{accent}"' in game_js
              for name, (accent, _, _) in puzzle_palette.items()))
check("Fernanda overrides hardcoded dark puzzle and chrome components",
      all(marker in css for marker in (
          'html[data-theme="fernanda"] .slot-reel', 'html[data-theme="fernanda"] .signal-btn',
          'html[data-theme="fernanda"] .mobile-menu', 'html[data-theme="fernanda"] .circuit-cell.blocked',
          'html[data-theme="fernanda"] .packet-cell.danger', 'html[data-theme="fernanda"] .modal-backdrop',
          'html[data-theme="fernanda"] .inv-item.equipped')))
check("existing cosmetic theme CSS remains available",
      all(marker in css for marker in ("body.theme-amber", "body.theme-blue", "body.theme-violet")))
check("theme controls have mobile sizing and touch targets",
      ".theme-choice-grid" in css and "min-height: 64px" in css
      and ".game-theme-bar select" in css and "min-height: 44px" in css
      and "@media (max-width: 480px)" in css)
readme = Path("README.md").read_text(encoding="utf-8")
check("README documents theme behavior and the new regression suite",
      "## Visual themes" in readme and "Fernanda" in readme and "test_themes.py" in readme)

print(f"\nPASSED: {passed} FAILED: {failed}")
if os.path.exists("/tmp/test_breach_themes.db"):
    os.remove("/tmp/test_breach_themes.db")
sys.exit(1 if failed else 0)
