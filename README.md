# Breach

A browser **puzzle hacker game** — the experimental sibling of [Dark Echo](https://github.com/christian11225/dark-echo).
Instead of turn-based combat, every target in Breach is a **real puzzle** you must solve
before your budget (turns or seconds) runs out.

## Core loop

1. **Pick a target** — each target is a puzzle at a certain level. Higher level = harder puzzle = better rewards.
2. **Solve it** — your budget (guesses/seconds/hints) scales with *your* level, skills and gear.
   Targets far above your level are intentionally near-impossible: level up and come back.
3. **Get rewarded** — credits, data, XP, sometimes crypto, consumables or **rare permanent gear**.

## Puzzle types

| Puzzle | Mechanic | Limit |
|---|---|---|
| 🔐 Code Crack | Mastermind-style deduction: exact (right digit, right place) / partial (right digit, wrong place) feedback | Turns (guesses) |
| 🔌 Grid Breach | Lights-Out: shut every port; clicking flips the cell + orthogonal neighbours | Seconds (timer) |

## Progression rules (by design)

- **Level gating:** puzzle difficulty scales with the *target* level; your budget scales with
  your *own* level + skills + equipped gear. Low level = impossible high targets.
- **Consumables are single-use** and the *only* thing the shop sells
  (Hint Chip, Extra Turn, Time Extension). You start with zero.
- **Permanent gear is never sold** — it drops rarely (6%, up to 12% for targets far above your
  level) when solving puzzles. Equip it in the Gear tab.
- **Skills** (Focus/Logic/Intuition) are bought with skill points, 1 per level-up. Levels are infinite.

## Accounts & security

- Accounts are **invite-only**: an admin generates one-time invite links on the `/admin` page.
- Optional TOTP 2FA at registration (default off), login rate limiting, Cloudflare Turnstile
  on login/password-reset, PBKDF2 password hashing, per-user state locks.
- Admin panel: invite management, user list, reset game/password/TOTP, delete users, SMTP settings.

## Run locally

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
ADMIN_USERNAME=admin ADMIN_PASSWORD=changeme123 COOKIE_SECURE=0 \
  venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8097
```

Then open http://localhost:8097 — the first admin is created from the env vars on first start.

## Tests

```bash
venv/bin/python test_breach.py   # standalone end-to-end API tests (83 checks)
```

## Stack

FastAPI + SQLite (plain sqlite3, WAL) + vanilla JS/CSS frontend. No build step, no ORM.
MIT licensed.
