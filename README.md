# Breach

A mobile-first browser **puzzle hacker game** — the successor to the deprecated [Dark Echo](https://github.com/christian11225/dark-echo).
Every target is a real puzzle with a limited budget. Solve puzzles to earn currencies, experience and rare loot; unlock harder targets as your own level and capabilities grow.

## Core rules

- **Target level sets difficulty.** Higher targets have larger or faster puzzles and better rewards.
- **Player level sets budget.** Your own level, skills and equipped gear determine turns, seconds, lives, scans and replays. High targets are intentionally near-impossible at low levels.
- **Consumables are single-use.** They provide hints, extra budget, replays, shields, undo and risk/reward effects.
- **Hints reduce rewards.** Each hint used lowers credit and XP rewards by 10% per hint, down to 25%. Intuition rank 1 grants one free hint per puzzle; every rank also reduces this penalty by 2%, and free hints still count toward it. Data and crypto are unaffected.
- **Permanent gear is rare.** It comes only from puzzle drops, crypto crates or random Slots prizes, never fixed-price sales. Duplicates convert to data.
- **Levels are infinite.** Every level grants a skill point; the XP curve grows gradually.

## Visual themes

- **Hacker** is the default dark terminal theme for new visitors and existing accounts.
- **Fernanda** is a colorful, playful pastel alternative with a warm multicolor base and golden stats. Each screen has one fixed palette shared by its panels, cards and buttons: for example, all targets and jump buttons are green, Skills is violet and Shop is pink. Puzzle colors are reserved for legend and filter dots; semantic risk, rarity and puzzle-state colors remain readable.
- Visitors can choose either core theme on the homepage. The browser keeps the choice locally and synchronizes it to the account after login; the in-game **Interface** selector saves it directly to the account.
- Amber, Blue and Violet remain cosmetic crate rewards. They stay locked until owned and are then explicitly selectable in the same Interface selector; the latest unlock no longer activates automatically.

## Six puzzle types

| Puzzle | Skill tested | Budget |
|---|---|---|
| 🔐 Code Crack | Deduction with exact/partial feedback | Seconds; 3–5 digits and six symbols; 4 digits from target 10, 5 from target 20; timer floor 75% |
| 🔌 Grid Breach | Lights-Out logic under pressure | Seconds |
| 📡 Signal Sequence | Simon-says memory | Lives and replays |
| 🧭 Circuit Route | Spatial planning with rotating ordinary tiles and fixed endpoints | Moves |
| 🧮 Logic Lock | Boolean reasoning with logic gates | Test attempts |
| 🕸️ Packet Path | Risk assessment and safe routing | Moves and scans |

The last four are unlocked through the Research Lab. Every puzzle supports hints and has been tested for solvability, input validation, win/loss handling and private-solution protection.

In Circuit Route, SOURCE and SINK are fixed endpoints: they never rotate and accept a neighbouring ordinary tile that points toward them. Between two ordinary tiles, both must point at each other. Ordinary straight tiles (`─` and `│`) still rotate clockwise, and alternate powered routes count. New boards use long generated routes, dashed blocked cells that cannot be rotated or powered, and ordinary decoys. The generator proves the stored route is restorable within the starting move budget (Overclock can later reduce it); higher tiers increase the board size and rotation pressure. Blocked cells are stored separately from tile masks so legacy saves keep their original behavior.

## Research

The Research Lab has 26 entries: 18 one-time puzzle/modifier/blueprint unlocks and 8 capped repeatable upgrades. Existing saves keep their original unlocks; repeatable ranks are stored separately in `research_ranks`.

Every card explains its exact current effect and the next rank's effect. Upgrade costs grow exponentially and each rank also raises the player-level requirement. Effects are deliberately limited to their stated system: target rerolls, modifier scans, crafting, duplicate-gear salvage, skill respecs, Daily Challenge bonuses, target choices, or data from zero-hint wins. Rank 0 preserves the original mechanics. Advanced blueprint items remain single-use consumables.

## Currencies

- **Credits:** buy consumables, pay the credit part of crafting and play fixed-stake Slots with transparent odds and rare jackpots.
- **Data:** research one-time unlocks and repeatable upgrade ranks; craft items; reroll targets; scan modifiers; respec skills.
- **Crypto:** buy loot crates. Crates have transparent odds, pity timers, weekly cosmetics and duplicate-to-data conversion.

## Slots

Slots has its own desktop and mobile-menu tab. Three compact stake buttons sit side by side, with a direct comparison of prizes, odds and reward tiers below them. Each spin shows three reels with three symbols and stops the reels one after another. The server generates and validates the final reels and prize before charging the stake; only three identical symbols on the highlighted center payline pay. Pairs and matches on the outer rows do not pay. **Bronze is credits only**, **Silver adds a 2.5% random-consumable prize but no permanent gear**, and **Gold adds consumables plus a 1.5% total permanent-gear chance**. Stakes, odds and prizes are public, out-of-tier outcomes fail closed without charging, and reduced-motion preferences are respected.

## Progression and operations

- **Skills:** general budget skills plus Coolhead, Scanner, Muscle Memory, Scavenger, Specialist and Efficient. Specialist boosts one chosen puzzle type. Full respec is available for data.
- **Modifiers:** Encrypted, No Hints, Unstable, Honeypot and Bonus Objective. Unknown modifier details can be scanned with data.
- **Daily Challenge:** a fixed-seed puzzle for players at the same level, with score bonuses and a leaderboard.
- **Mainframe:** a two-stage boss operation from level 5, with multiplied final rewards and one attempt per UTC day. Hint usage carries across both stages.
- **Mastery:** 10/50/100 solves per puzzle type grant data, crypto and selectable titles. Crates can also unlock cosmetic terminal themes for the Interface selector.

## Accounts and security

- Invite-only registration; first admin comes from `ADMIN_USERNAME` / `ADMIN_PASSWORD`.
- Optional TOTP 2FA, login rate limiting, PBKDF2 password hashing and Cloudflare Turnstile.
- Admin panel for invites, users, game/password/TOTP resets, deletion and SMTP settings.
- Generated circuit/logic solutions and Packet Path honeypots are never included in public puzzle views. Signal Sequence playback data is intentionally public because the browser must show the sequence.
- Per-user locks serialize state updates; rewards and puzzle settlement happen exactly once.

## Run locally

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
ADMIN_USERNAME=admin ADMIN_PASSWORD=changeme123 COOKIE_SECURE=0 \
  venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8097
```

Open http://localhost:8097. The first admin is created from the environment on first start.

## Tests

```bash
venv/bin/python test_breach.py                 # original end-to-end regression: 90 checks
venv/bin/python test_expansion.py              # full expansion integration: 141 checks
venv/bin/python test_balance_update.py         # timer/hint/Slots/settlement: 96 checks
venv/bin/python test_research_upgrades.py      # Research ranks/effects/migration: 63 checks
venv/bin/python test_puzzle_signal_logic.py    # Signal/Logic modules: 166 checks
venv/bin/python test_puzzle_circuit_packet.py  # Circuit/Packet modules: 15 unittest cases
venv/bin/python test_themes.py                 # theme state/API/UI: 70 checks
```

The frontend is vanilla JS/CSS with no build step. Python and JavaScript syntax checks are run before deployment.

## Stack

FastAPI + SQLite (plain sqlite3, WAL) + vanilla JS/CSS. No ORM and no frontend build step. MIT licensed.
