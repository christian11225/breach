#!/usr/bin/env python3
"""Breach — full expansion integration tests (six puzzles and progression systems)."""
import sys, os, time, random, logging
sys.path.insert(0, ".")
os.environ["BREACH_DB"] = "/tmp/test_breach_expansion.db"
os.environ["TURNSTILE_SECRET"] = ""
os.environ["COOKIE_SECURE"] = "0"
if os.path.exists("/tmp/test_breach_expansion.db"):
    os.remove("/tmp/test_breach_expansion.db")

from collections import deque
from fastapi.testclient import TestClient
from app.main import app
from app import database as db
from app.game import state as st, engine, content
from app.game.puzzles import grid_breach, circuit_route, code_crack

logging.disable(logging.CRITICAL)
passed = failed = 0

def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print(f"  ✓ {name}")
    else:
        failed += 1
        print(f"  ✗ FAIL: {name}")


def load():
    return db.load_game_state(1)


def save(state):
    db.save_game_state(1, state)


def fresh(level=20, research=True):
    state = st.default_state()
    state["level"] = level
    state["credits"] = 100000
    state["data"] = 100000
    state["crypto"] = 1000
    state["skill_points"] = 100
    if research:
        state["research"] = list(content.RESEARCH)
    save(state)
    return state


def post(path, body=None):
    return c.post(path, json=body or {})


def start(puzzle_type, level=1, modifier=""):
    return post("/api/puzzle/start", {"type": puzzle_type, "target_level": level, "modifier_id": modifier})


def start_assigned_modifier(modifier_id, puzzle_type=None):
    for _ in range(30):
        targets = c.get("/api/targets").json()["targets"]
        target = next((t for t in targets if not t["locked"] and t.get("modifier_id") == modifier_id
                       and (puzzle_type is None or t["type"] == puzzle_type)), None)
        if target:
            return start(target["type"], target["target_level"], modifier_id)
        post("/api/targets/reroll")
    raise AssertionError(f"No assigned target found for modifier {modifier_id}")


def make_time_generous():
    state = load()
    active = state.get("active")
    if not active:
        return
    if active.get("time_max"):
        active["deadline"] = time.time() + 999
        active["time_max"] = 999
    if active.get("turns_max"):
        active["turns_left"] = 999
        active["turns_max"] = 999
    save(state)


def packet_route(active):
    size = active["size"]
    start_cell = tuple(active["position"])
    goal = tuple(active["goal"])
    honeypots = {tuple(cell) for cell in active["honeypots"]}
    queue = deque([start_cell])
    previous = {start_cell: None}
    while queue:
        cell = queue.popleft()
        if cell == goal:
            break
        r, c = cell
        for nr, nc in ((r-1,c),(r+1,c),(r,c-1),(r,c+1)):
            nxt = (nr, nc)
            if not (0 <= nr < size and 0 <= nc < size) or nxt in honeypots or nxt in previous:
                continue
            previous[nxt] = cell
            queue.append(nxt)
    if goal not in previous:
        raise AssertionError("No safe test route")
    path = []
    cell = goal
    while cell != start_cell:
        path.append(cell)
        cell = previous[cell]
    return list(reversed(path))


def solve_active():
    """Solve the current puzzle through the public API, reading private test state."""
    make_time_generous()
    state = load()
    active = state["active"]
    ptype = active["type"]
    response = None
    if ptype == "code_crack":
        response = post("/api/puzzle/guess", {"guess": active["code"]})
    elif ptype == "grid_breach":
        solution = grid_breach.solve_grid(active["grid"])
        assert solution is not None
        for r, c in solution:
            response = post("/api/puzzle/click", {"r": r, "c": c})
            if response.json().get("status") == "won":
                break
    elif ptype == "signal_sequence":
        for value in active["sequence"]:
            response = post("/api/puzzle/signal", {"value": value})
            if response.json().get("status") == "won":
                break
    elif ptype == "circuit_route":
        grid = active["grid"]
        solution = active["solution"]
        for r in range(active["size"]):
            for c in range(active["size"]):
                rotations = 0
                while grid[r][c] != solution[r][c] and rotations < 4:
                    response = post("/api/puzzle/rotate", {"r": r, "c": c})
                    grid[r][c] = circuit_route.rotate_mask(grid[r][c])
                    rotations += 1
                    if response.json().get("status") == "won":
                        return response
        # Alternative connections can win before every tile matches the original solution.
        if response is None:
            response = post("/api/puzzle/rotate", {"r": 0, "c": 0})
    elif ptype == "logic_lock":
        response = post("/api/puzzle/logic", {"gates": active["solution"]})
    elif ptype == "packet_path":
        for r, c in packet_route(active):
            response = post("/api/puzzle/packet", {"r": r, "c": c, "mode": "move"})
            if response.json().get("status") == "won":
                break
    else:
        raise AssertionError(f"Unknown puzzle type {ptype}")
    assert response is not None, ptype
    return response


with TestClient(app) as c:
    db.create_user("admin1", "adminpass123", is_admin=True)
    r = post("/api/login", {"username": "admin1", "password": "adminpass123"})
    check("login", r.status_code == 200)

    print("== research locks and Signal Sequence ==")
    fresh(level=1, research=False)
    r = start("signal_sequence", 1)
    check("locked puzzle rejected", r.json().get("ok") is False)
    state = load()
    state["level"] = 5
    state["data"] = 600
    save(state)
    r = post("/api/research", {"item_id": "unlock_signal"})
    check("research signal unlock", r.json().get("ok") is True)
    check("research deducts data", load()["data"] == 0)
    r = start("signal_sequence", 1)
    check("signal starts after research", r.json().get("ok") is True)
    active = r.json()["state"]["active"]
    check("signal view has sequence", len(active["sequence"]) >= 3)
    check("signal view has lives", active["lives_left"] >= 1)
    state = load()
    state["consumables"] = {"extra_life": 1, "slow_motion": 1, "replay": 1, "hint": 1}
    state["active"]["replays_left"] = 1
    save(state)
    lives = load()["active"]["lives_left"]
    r = post("/api/consumable/use", {"item_id": "extra_life"})
    check("extra life works", r.json().get("ok") is True and r.json()["state"]["active"]["lives_left"] == lives + 1)
    speed = load()["active"]["speed_ms"]
    r = post("/api/consumable/use", {"item_id": "slow_motion"})
    check("slow motion works", r.json()["state"]["active"]["speed_ms"] == speed + 300)
    playback = load()["active"]["playback_id"]
    r = post("/api/consumable/use", {"item_id": "replay"})
    check("replay chip works", r.json()["state"]["active"]["playback_id"] == playback + 1)
    r = post("/api/puzzle/replay")
    check("free replay works", r.json().get("ok") is True and r.json()["state"]["active"]["replays_left"] == 0)
    r = post("/api/puzzle/hint")
    check("signal hint works", r.json().get("ok") is True and r.json()["state"]["active"]["hint"] is not None)
    r = solve_active()
    check("signal wins through API", r.json().get("status") == "won")
    check("signal reward granted", r.json().get("reward", {}).get("credits", 0) > 0)

    print("== Circuit Route ==")
    fresh()
    r = start("circuit_route", 2)
    check("circuit starts", r.json().get("ok") is True)
    active = r.json()["state"]["active"]
    check("circuit hides solution", "solution" not in active and "solution_path" not in active)
    r = post("/api/puzzle/rotate", {"r": 99, "c": 0})
    check("circuit invalid rotation rejected", r.json().get("ok") is False)
    state = load()
    state["consumables"] = {"undo": 1, "hint": 1}
    save(state)
    before = load()["active"]["grid"]
    blocked = {tuple(cell) for cell in state["active"].get("blocked", [])}
    size = state["active"]["size"]
    endpoints = {(0, 0), (size - 1, size - 1)}
    rotate_cell = next((r, c) for r in range(size) for c in range(size)
                       if (r, c) not in blocked and (r, c) not in endpoints)
    r = post("/api/puzzle/rotate", {"r": rotate_cell[0], "c": rotate_cell[1]})
    check("circuit rotation works", r.json().get("ok") is True)
    r = post("/api/consumable/use", {"item_id": "undo"})
    check("circuit undo works", r.json().get("ok") is True and r.json()["state"]["active"]["grid"] == before)
    r = post("/api/puzzle/hint")
    check("circuit hint works", r.json().get("ok") is True and len(r.json()["state"]["active"]["hint"]) == 2)
    r = solve_active()
    check("circuit wins through API", r.json().get("status") == "won")
    check("circuit reward granted", r.json().get("reward", {}).get("credits", 0) > 0)

    print("== Logic Lock ==")
    fresh()
    r = start("logic_lock", 2)
    check("logic starts", r.json().get("ok") is True)
    active = r.json()["state"]["active"]
    check("logic hides solution", "solution" not in active)
    check("logic table complete", len(active["table"]) == 2 ** active["inputs"])
    turns = load()["active"]["turns_left"]
    r = post("/api/puzzle/logic", {"gates": ["BAD"] * active["gates_count"]})
    check("logic invalid gates rejected", r.json().get("ok") is False)
    check("invalid logic submit costs no turn", load()["active"]["turns_left"] == turns)
    state = load()
    state["consumables"] = {"hint": 1}
    save(state)
    r = post("/api/puzzle/hint")
    check("logic hint works", r.json().get("ok") is True and "gate" in r.json()["state"]["active"]["hint"])
    r = solve_active()
    check("logic wins through API", r.json().get("status") == "won")
    check("logic reward granted", r.json().get("reward", {}).get("credits", 0) > 0)

    print("== Packet Path ==")
    fresh()
    r = start("packet_path", 2)
    check("packet starts", r.json().get("ok") is True)
    active = r.json()["state"]["active"]
    check("packet hides honeypots", "honeypots" not in active and "safe_path" not in active)
    scans = load()["active"]["scans_left"]
    r = post("/api/puzzle/packet", {"r": 0, "c": 0, "mode": "scan"})
    check("packet scan works", r.json().get("ok") is True)
    check("packet scan consumes scan", r.json()["state"]["active"]["scans_left"] == scans - 1)
    check("packet scan reveals node", r.json()["state"]["active"]["revealed"].get("0,0") == "safe")
    state = load()
    state["consumables"] = {"deep_scan": 1, "decoy": 1, "hint": 1}
    save(state)
    r = post("/api/consumable/use", {"item_id": "deep_scan"})
    check("deep scan works", r.json().get("ok") is True and r.json()["state"]["active"]["scans_left"] == scans + 1)
    r = post("/api/consumable/use", {"item_id": "decoy"})
    check("decoy shield works", r.json()["state"]["active"]["shield"] == 1)
    r = post("/api/puzzle/packet", {"r": 2, "c": 2, "mode": "move"})
    check("packet nonadjacent move rejected", r.json().get("ok") is False)
    r = post("/api/puzzle/hint")
    check("packet hint works", r.json().get("ok") is True and len(r.json()["state"]["active"]["hint"]) == 2)
    r = solve_active()
    check("packet wins through API", r.json().get("status") == "won")
    check("packet reward granted", r.json().get("reward", {}).get("credits", 0) > 0)

    print("== crafting, blueprints and overclock ==")
    fresh(research=False)
    r = post("/api/shop/buy", {"item_id": "slow_motion"})
    check("blueprint locks shop item", r.json().get("ok") is False)
    r = post("/api/research", {"item_id": "bp_slow"})
    check("blueprint research works", r.json().get("ok") is True)
    r = post("/api/shop/buy", {"item_id": "slow_motion"})
    check("blueprint unlocks shop item", r.json().get("ok") is True)
    before = load()
    r = post("/api/shop/craft", {"item_id": "slow_motion"})
    after = load()
    check("crafting works", r.json().get("ok") is True)
    check("crafting deducts both currencies",
          after["credits"] == before["credits"] - content.CONSUMABLES["slow_motion"]["craft"]["credits"] and
          after["data"] == before["data"] - content.CONSUMABLES["slow_motion"]["craft"]["data"])
    state = load()
    state["consumables"]["overclock"] = 1
    state["research"].append("bp_overclock")
    save(state)
    r = start("code_crack", 1)
    deadline = load()["active"]["deadline"]
    r = post("/api/consumable/use", {"item_id": "overclock"})
    check("overclock doubles reward multiplier", r.json()["state"]["active"]["reward_mult"] == 2)
    check("overclock reduces remaining time", load()["active"]["deadline"] < deadline)
    r = solve_active()
    check("overclock applies to reward", r.json().get("reward", {}).get("reward_mult") == 2)

    print("== modifiers, scans and rerolls ==")
    fresh()
    board = c.get("/api/targets").json()["targets"]
    unmodified = next(t for t in board if not t.get("modifier"))
    r = start(unmodified["type"], unmodified["target_level"], "bonus")
    check("unassigned modifier rejected", r.json().get("ok") is False)
    content_response = c.get("/api/content").json()
    check("content API hides modifier details",
          all("desc" not in mod and "reward_mult" not in mod
              for mod in content_response["modifiers"].values()))
    r = post("/api/targets/reroll")
    check("target reroll works", r.json().get("ok") is True and len(r.json().get("targets", [])) > 0)
    check("reroll deducts data", r.json().get("spent") == engine.reroll_cost(load()))
    targets = None
    for _ in range(20):
        targets = c.get("/api/targets").json()["targets"]
        if any(t.get("modifier") for t in targets):
            break
        post("/api/targets/reroll")
    modified = next((t for t in targets if t.get("modifier")), None)
    check("modified target exists", modified is not None)
    if modified:
        check("unscanned modifier hidden", modified["modifier"]["scanned"] is False and modified["modifier"]["reward_mult"] is None)
        r = post("/api/targets/scan", {"key": modified["key"]})
        check("modifier scan works", r.json().get("ok") is True)
        check("scanned modifier revealed", r.json()["target"]["modifier"]["scanned"] is True and r.json()["target"]["modifier"]["reward_mult"] is not None)
    # No Hints modifier disables even owned Hint Chips.
    state = load()
    state["consumables"]["hint"] = 2
    save(state)
    r = start_assigned_modifier("no_hints")
    check("no-hints target starts", r.json().get("ok") is True)
    r = post("/api/puzzle/hint")
    check("no-hints blocks hint chips", r.json().get("ok") is False)
    post("/api/puzzle/abandon")
    # Encrypted reduces budget and increases reward multiplier.
    r = start_assigned_modifier("encrypted", "code_crack")
    check("encrypted target starts", r.json().get("ok") is True)
    normal_time = engine.budget(load(), "code_crack")["time"]
    active = load()["active"]
    reduced_budget = max(1, int(normal_time * 0.8 + 0.5))
    target_mult = content.target_difficulty("code_crack", active["target_level"])["time_mult"]
    expected_time = max(15, int(reduced_budget * target_mult + 0.5))
    check("encrypted reduces timer budget", active["time_max"] == expected_time and expected_time < normal_time)
    check("encrypted reward multiplier", load()["active"]["reward_mult"] == 1.5)
    post("/api/puzzle/abandon")
    # Honeypot charges credits on failure.
    state = load()
    state["credits"] = 1000
    save(state)
    r = start_assigned_modifier("honeypot", "code_crack")
    check("honeypot target starts", r.json().get("ok") is True)
    active = load()["active"]
    wrong = [str((int(d) + 1) % active["symbols"]) for d in active["code"]]
    if wrong == active["code"]:
        wrong = [str((int(d) + 2) % active["symbols"]) for d in active["code"]]
    state = load()
    state["active"]["deadline"] = time.time() - 1
    save(state)
    r = post("/api/puzzle/guess", {"guess": wrong})
    check("honeypot loss recorded", r.json().get("lost") is True)
    check("honeypot charges 10 percent", r.json().get("loss", {}).get("credits_lost") == 100)
    post("/api/puzzle/abandon")
    # Bonus objective pays crypto for a fast win.
    r = start_assigned_modifier("bonus")
    check("bonus target starts", r.json().get("ok") is True)
    r = solve_active()
    check("bonus objective pays crypto", r.json().get("reward", {}).get("bonus_crypto", 0) > 0)

    print("== specialization and respec ==")
    fresh()
    r = post("/api/skill/upgrade", {"skill_id": "specialist"})
    check("specialist skill upgrades", r.json().get("ok") is True)
    before = engine.budget(load(), "code_crack")["time"]
    r = post("/api/skill/specialize", {"puzzle_type": "code_crack"})
    check("specialization selected", r.json().get("ok") is True)
    after = engine.budget(load(), "code_crack")["time"]
    check("specialization boosts chosen puzzle", after == before + 3)
    r = post("/api/skill/respec")
    check("respec works", r.json().get("ok") is True and r.json().get("refunded") == 1)
    check("respec clears skills", load()["skills"] == {} and load()["specialization"] == "")

    print("== crypto crates ==")
    fresh()
    state = load()
    state["crypto"] = 0
    save(state)
    r = post("/api/crates/open", {"crate_id": "standard"})
    check("crates require crypto", r.json().get("ok") is False)
    state["crypto"] = 100
    save(state)
    r = c.get("/api/crates")
    check("crate odds public", "odds" in r.json()["crates"]["standard"])
    check("weekly cosmetic public", bool(r.json().get("weekly_cosmetic")))
    crypto = load()["crypto"]
    r = post("/api/crates/open", {"crate_id": "standard"})
    check("crate opens", r.json().get("ok") is True and bool(r.json().get("result")))
    check("crate deducts crypto", load()["crypto"] == crypto - content.CRATES["standard"]["price"])
    check("crate stats recorded", load()["stats"]["crates_opened"] == 1)
    state = load()
    state["crate_pity"]["standard"] = content.CRATES["standard"]["pity"] - 1
    save(state)
    r = post("/api/crates/open", {"crate_id": "standard"})
    result = r.json()["result"]
    check("crate pity triggers", result.get("forced_by_pity") is True)
    check("crate pity gives epic or legendary", result.get("outcome") in ("gear_epic", "gear_legendary"))
    check("crate pity resets", result.get("pity") == 0)
    state = load()
    data_before = state["data"]
    duplicate = engine.grant_gear(state, "gear_time", random.Random(1))
    engine.grant_gear(state, "gear_time", random.Random(2))
    data_before = state["data"]
    duplicate = engine.grant_gear(state, "gear_time", random.Random(3))
    check("duplicate gear converts to data", duplicate.get("duplicate") is True and state["data"] > data_before)
    cosmetic = content.COSMETICS[0]
    engine._grant_cosmetic(state, cosmetic)
    data_before = state["data"]
    duplicate_cosmetic = engine._grant_cosmetic(state, cosmetic)
    check("duplicate cosmetic converts to data", duplicate_cosmetic.get("duplicate") is True and state["data"] > data_before)

    print("== daily challenge and leaderboard ==")
    fresh(research=False)
    info1 = engine.daily_info(load())
    info2 = engine.daily_info(load())
    check("daily seed deterministic", info1["seed"] == info2["seed"])
    r = c.get("/api/daily")
    check("daily seed not public", "seed" not in r.json()["daily"])
    r = post("/api/daily/start")
    check("daily starts even when puzzle locked", r.json().get("ok") is True)
    check("daily marker present", bool(load()["active"].get("daily")))
    r = solve_active()
    check("daily wins", r.json().get("status") == "won")
    check("daily score and bonus granted", r.json().get("daily", {}).get("score", 0) > 0 and r.json()["daily"]["crypto"] > 0)
    r = post("/api/daily/start")
    check("daily cannot be repeated", r.json().get("ok") is False)
    r = c.get("/api/daily/leaderboard")
    check("daily leaderboard contains player", any(row["username"] == "admin1" for row in r.json()["leaders"]))

    print("== Mainframe ==")
    fresh(level=4)
    r = post("/api/mainframe/start")
    check("mainframe level gate", r.json().get("ok") is False)
    fresh(level=5)
    r = post("/api/mainframe/start")
    check("mainframe starts", r.json().get("ok") is True)
    check("mainframe stage one", load()["active"]["mainframe"]["stage"] == 1)
    check("mainframe attempt recorded", bool(load()["mainframe_last"]))
    r = post("/api/mainframe/start")
    check("mainframe once per day", r.json().get("ok") is False)
    r = solve_active()
    check("mainframe advances to stage two", r.json().get("mainframe_stage") == 2)
    check("mainframe stage one gives no normal reward", "reward" not in r.json())
    check("mainframe stage two active", load()["active"]["mainframe"]["stage"] == 2)
    r = solve_active()
    check("mainframe completes", bool(r.json().get("mainframe_complete")))
    check("mainframe multiplied reward", r.json().get("reward", {}).get("reward_mult", 0) >= content.MAINFRAME_REWARD_MULT)
    check("mainframe win recorded", load()["mainframe_wins"] == 1)

    print("== mastery and titles ==")
    fresh()
    state = load()
    state["puzzles_solved"]["code_crack"] = 10
    save(state)
    r = c.get("/api/state")
    check("mastery unlocks at ten", any(item["key"] == "code_crack:10" for item in r.json().get("mastery_unlocked", [])))
    check("mastery title granted", any("Code Crack Initiate" == title for title in load()["titles"]))
    r = post("/api/title", {"title": "Code Crack Initiate"})
    check("title selection works", r.json().get("ok") is True and load()["active_title"] == "Code Crack Initiate")
    r = post("/api/title", {"title": "Not unlocked"})
    check("invalid title rejected", r.json().get("ok") is False)
    state = load()
    state["puzzles_solved"]["code_crack"] = 100
    save(state)
    r = c.get("/api/state")
    unlocked = {item["key"] for item in r.json().get("mastery_unlocked", [])}
    check("mastery unlocks fifty and hundred", {"code_crack:50", "code_crack:100"}.issubset(unlocked))

    print("== frontend regression markers ==")
    js = open("app/static/js/game.js").read()
    check("start uses event delegation", 'actionButton("start"' in js and "dataAttrs" in js)
    check("broken start quote removed", 't.type + "\\","' not in js)
    for marker in ("renderSignalSequence", "renderCircuitRoute", "renderLogicLock", "renderPacketPath",
                   "renderResearch", "renderOperations", "showCrateModal"):
        check("frontend contains " + marker, marker in js)
    r = c.get("/game")
    check("game page has new tabs", b"Research" in r.content and b"Operations" in r.content or b"Ops" in r.content)
    check("Code Crack uses persistent selection", "ccSelection: []" in js and "function renderCcDisplay()" in js and "renderCcDisplay();" in js)
    check("Code Crack has digit buttons", 'action === "cc-pick"' in js and 'id="cc-symbols"' in js and 'id="cc-display"' in js)
    check("Code Crack text input removed", "cc-input" not in js)
    check("Code Crack uses Dark Echo log and vault UI", 'class="hack-log cc-history"' in js and "VAULT CRACKED" in js and "VAULT LOCKED DOWN" in js)
    check("partial scoring handles wrong places", code_crack._score(list("123"), list("312")) == (0, 3))
    check("partial scoring handles duplicates", code_crack._score(list("414"), list("441")) == (1, 2))
    check("partial scoring excludes exact duplicates", code_crack._score(list("111"), list("112")) == (2, 0))
    import glob
    pages = {path: open(path).read() for path in glob.glob("app/static/*.html")}
    check("Skills icon on desktop and mobile", 'data-tab="skills">📈 Skills' in pages["app/static/index.html"] and 'skills: "📈 Skills"' in js)
    check("computer favicon on every page", all('rel="icon"' in html and "💻" in html for html in pages.values()))
    check("dynamite favicon removed", all("font-size='90'>🧨" not in html for html in pages.values()))
    target_html = pages["app/static/index.html"]
    check("target jump nav is above onboarding and targets", target_html.index('id="target-jump-nav"') < target_html.index('id="onboarding-panel"') < target_html.index('id="available-targets"'))
    check("target jump buttons and anchors are wired", 'actionButton("jump-target"' in js and 'id="target-group-' in js and 'action === "jump-target"' in js and "function jumpToTarget" in js and "scrollIntoView" in js)
    css = open("app/static/css/style.css").read()
    check("target jump nav has mobile layout and sticky offsets", "grid-template-columns: repeat(2, minmax(0, 1fr))" in css and ".target-jump-buttons button.btn" in css and "min-height: 44px" in css and "scroll-margin-top: 160px" in css and "@media (min-width: 700px)" in css and '$("available-targets").scrollIntoView' in js)
    all_puzzles = list(content.PUZZLE_TYPES)
    expected_skill_puzzles = {
        "focus": [p for p, d in content.PUZZLE_TYPES.items() if "base_time" in d],
        "logic": [p for p, d in content.PUZZLE_TYPES.items() if "base_turns" in d],
        "intuition": all_puzzles,
        "coolhead": [p for p, d in content.PUZZLE_TYPES.items() if "base_lives" in d],
        "scanner": [p for p, d in content.PUZZLE_TYPES.items() if "base_scans" in d],
        "replay": [p for p, d in content.PUZZLE_TYPES.items() if "base_replays" in d],
        "scavenger": all_puzzles,
        "specialist": all_puzzles,
        "efficient": all_puzzles,
    }
    check("skill puzzle metadata matches budget mechanics", all(content.SKILLS[sid].get("puzzles") == puzzles for sid, puzzles in expected_skill_puzzles.items()))
    check("consumable puzzle metadata is valid", all(item.get("puzzles") and set(item["puzzles"]).issubset(all_puzzles) for item in content.CONSUMABLES.values()))
    check("puzzle legends are above skills and shop", target_html.index('id="skills-puzzle-legend"') < target_html.index('id="skills-list"') and target_html.index('id="shop-puzzle-legend"') < target_html.index('id="shop-list"'))
    check("puzzle dots are wired on skills shop and crates", all(marker in js for marker in ("const PUZZLE_COLORS", "function puzzleDot", "function puzzleApplicability", "puzzleApplicability(skill.puzzles", "puzzleApplicability(item.puzzles", 'puzzleApplicability(puzzleTypes, "Possible rewards")', 'renderPuzzleLegend("skills-puzzle-legend")', 'renderPuzzleLegend("shop-puzzle-legend")')))
    check("puzzle dot and legend styling is responsive", all(marker in css for marker in (".puzzle-legend-items", ".puzzle-dot", ".puzzle-applicability", "border-radius: 50%", "grid-template-columns: repeat(2, minmax(0, 1fr))")))
    check("level-up popup shows old new level and skill points", all(marker in js for marker in ("function levelUpHeroHtml", "data-old-level", "data-new-level", "data-levels-gained", "levelWord", "pointWord", "Total available:")))
    check("level-up popup preserves puzzle rewards and normal modal", all(marker in js for marker in ("const levelUp = levelsGained > 0", "PUZZLE REWARD", "r.consumable_drop", "gearRevealHtml(r.gear_drop)", '"MAINFRAME COMPLETE" : "REWARD"')))
    check("level-up popup has animation and reduced-motion support", all(marker in css for marker in (".level-up-hero", ".level-up-rewards", "@keyframes levelUpGlow", "@keyframes levelUpIcon", "prefers-reduced-motion: reduce")))
    check("puzzle filter state and click actions exist", all(marker in js for marker in ('puzzleFilter: ""', "function puzzleMatchesFilter", 'action === "filter-puzzle"', 'action === "clear-puzzle-filter"')))
    check("puzzle legend buttons expose selection and reset", all(marker in js for marker in ('data-action="filter-puzzle"', "aria-pressed", "puzzle-filter-clear", "Show all", "puzzle-filter-status")))
    check("skills shop and specialization honor puzzle filter", all(marker in js for marker in ("filter(id => puzzleMatchesFilter(skills[id].puzzles))", "filter(id => puzzleMatchesFilter(items[id].puzzles))", "isPuzzleUnlocked(ptype) && puzzleMatchesFilter([ptype])", "Crates have random rewards and are not filtered")) and "button.puzzle-legend-item.selected" in css)

print(f"\nPASSED: {passed} FAILED: {failed}")
sys.exit(1 if failed else 0)
