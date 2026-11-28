<h1 align="center">☯ Mystic Council</h1>

<p align="center">
A multi-agent Chinese metaphysics system · 24 divination schools · a cyber-avatar decision tree
</p>

<p align="center">
<a href="README.md">简体中文</a> | English
</p>

<p align="center">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-3f6b4f.svg">
  <img alt="python" src="https://img.shields.io/badge/python-3.10%2B-1c4a42.svg">
  <img alt="tests" src="https://img.shields.io/badge/tests-70%20passed-3f6b4f.svg">
  <a href="https://github.com/redmaplewww/mystic-council/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/redmaplewww/mystic-council/actions/workflows/ci.yml/badge.svg"></a>
</p>

> 24 divination schools, East and West, sit in one council: independent chart casting → adversarial debate → vote → synthesized report (dissenting opinions preserved).
>
> **Cyber Avatar** uses a five-layer profile to simulate your choices. Compare readings for each option, then pick a path for the avatar to follow over three to five years.

Built with **LangGraph 1.2**. Each school is an agent (deterministic chart engine + persona LLM). Every random draw is auditable and reproducible from a stored seed; every debate round is checkpointed and replayable.

## Web frontend

Open `http://127.0.0.1:8420` to enter the local workspace.

- **💬 Chat casting** — ask a question, the system picks the question type and assembles a council or a quick reading
- **🏛️ Council hall** — full form → three-tier school picker → live debate feed → final report
- **📿 Solo reading** — one master, a detailed reading plus raw chart JSON, with follow-up conversation memory
- **🧠 Memory** — birth profile (reused across the app) and all past council/solo sessions
- **🤖 Cyber Avatar (`avatar.html`)** — build a profile, read a decision, explore a life timeline, or calibrate the avatar through conversation. The ink-and-gold interface uses Chinese serif headings and celestial chart linework. Play, pause, or select a year on the animated timeline.

## Accounts

- Register / login / logout: PBKDF2-SHA256 (200k rounds, random salt), HttpOnly cookie (30 days), also supports `Authorization: Bearer`
- All user data is scoped by `user_id`: birth profile, council/solo history, avatar profile, interviews, calibration, chats, runs and decision trees
- The local workspace restores the active session or the oldest local profile. It creates a local profile on first use. Automatic sign-in requires a direct loopback connection, so run this interface on a loopback address.
- Endpoints include `POST /api/auth/local | register | login | logout` and `GET /api/auth/me`.

## Requirements

- Python 3.10+ (**3.11 recommended**; on 3.12 `pyswisseph` compiles from source and `pip install "ephem>=4.2"` is advised)
- Windows / Linux / macOS, no GPU
- Node 22 optional (iztro fallback)
- **Qimen (optional)**: `kinqimen` pins legacy `ephem==4.1.3` (no wheels for Python 3.11+). Enable with:
  ```bash
  pip install "ephem>=4.2" "sxtwl==2.0.6"
  pip install --no-deps "kinqimen==0.0.6.6"
  ```

## Quick start

```bash
cd mystic-council
python -m venv .venv
.venv\Scripts\pip install -e ".[ziwei-py]"     # Linux/macOS: .venv/bin/pip
copy .env.example .env
.venv\Scripts\python.exe -m uvicorn mystic.api.app:app --port 8420
```

No API key? Run in offline mode (real chart engines, fake LLM):

```bash
MYSTIC_FAKE_LLM=1 .venv/Scripts/python.exe -m uvicorn mystic.api.app:app --port 8420
```

## LLM profiles

`configs/llm_profiles.json` holds switchable profiles (`MYSTIC_LLM_PROFILE=<name>`); explicit `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` env vars take precedence. The file is gitignored. Preflight check: `python scripts/preflight.py`.

## Architecture

```
intake(select schools) → rituals(interrupt) → fan_out_readings(Send × N)
→ set_agenda → [start_round → fan_out_debate → converge]×R
→ fan_out_votes → tally → synthesize → END
```

- **Send API** for dynamic parallel fan-out
- **interrupt + Command(resume)** for casting rituals (six-line coin toss, tarot draw, number casting, character interpretation, oracle sticks)
- **Checkpointing** via AsyncSqliteSaver for replay from any node
- **Convergence**: consensus / stalemate / continue, capped by `MYSTIC_MAX_ROUNDS`
- **Voting**: every school votes for the claim it truly accepts; difflib clustering, ties broken by the moderator

## Cyber Avatar & decision simulation (`src/mystic/avatar/`)

- **Five-layer profile** — facts, personality (Big Five, decision style, risk appetite, agency), values (8 weights, goals, fears, bottom lines), style, mystic facets (Bazi / Ziwei / Vedic) with tension analysis. Every trait carries evidence, versions bump on update, the whole chain is auditable in `avatar_events`.
- **Pipeline** — seed mining (history, zero effort) → adaptive interview (T1 10 / T2 25 / T3 48 questions; deterministic option mapping, batched LLM extraction for free text) → mystic layer (deterministic engines).
- **Calibration** — held-out situational questions (blind avatar vs user) + **historical back-testing** (blind the outcome, let the avatar re-decide real past events) → a 0–100 consistency score; corrections produce profile patches.
- **Multi-school council per node** — 2–4 schools from different paradigms per node, with **six-facet verdicts** (career, wealth, marriage, health, relationships, inner growth), supporting schools per facet, and preserved dissent. Unaddressed facets are marked "not covered by any school" rather than invented.
- **Decision simulation** compares the fortune, opportunities, and risks of each option. Choose one path and a duration of three, four, or five years. The avatar follows your profile and records changes in career, finances, relationships, and wellbeing each year. Existing branching runs remain available in history.
- **Panorama** — starting from the user's own profile and current age, simulate 18 years with theme nodes (current state, career, partnership, marriage, children, housing, career fork, midlife checkpoint, eldercare, mid-course review), cross-checked with the birth chart's luck cycles.

## 24 schools

| Faction | Schools |
|---|---|
| Fate | Bazi (lunar_python) · Ziwei (iztro-py) · Chenggu · Heluo · Name numerology |
| Three Styles | Qimen (kinqimen, optional) · Liuren (kinliuren) · Taiyi (kintaiyi) |
| Divination | Liuyao · Meihua · Guanyin oracle (100 lots) · Character reading |
| Feng shui | Bazhai · Xuankong flying stars |
| Western | Astrology (kerykeion) · Tarot (78 cards) · Numerology · Cartomancy · Runes |
| World | Vedic (pyswisseph + Vimshottari) · Nine Star Ki · Mayan · Ogham |
| Modern | Human Design |

## Directory

```
src/mystic/
├── engines/    # 24 deterministic chart engines
├── schools/    # school registry
├── graph/      # LangGraph state / school_agent / moderator / council
├── avatar/     # profile, interview, calibrate, persona, nodes, trajectory, decision_tree, panorama
├── prompts/    # persona and debate prompts
├── api/        # FastAPI + WebSocket + avatar routes + auth
├── data/       # tarot 78 / oracle 100 / avatar question bank
├── llm.py      # OpenAI-compatible LLM wrapper + fake mode + concurrency gate
└── cli.py
web/static/     # main SPA + standalone avatar.html / avatar.js / auth.js
docs/research/  # research notes
tests/          # 70 tests (engines, graph, avatar, auth, API)
```

## Configuration (.env)

| Variable | Description |
|---|---|
| `DEEPSEEK_API_KEY` | Required in live mode; switch vendors via `LLM_BASE_URL` / `LLM_MODEL` |
| `MYSTIC_LLM_PROFILE` | Select a profile from `configs/llm_profiles.json` |
| `MYSTIC_MAX_ROUNDS` | Debate round cap (default 2) |
| `MYSTIC_MAX_SCHOOLS` | Max schools per council (default 24) |
| `MYSTIC_MAX_CONCURRENCY` | LLM concurrency gate (default 8) |
| `MYSTIC_FAKE_LLM` | `1` = offline simulation |

## Known boundaries

- Public-domain data versions are documented in the source; some tabulations are simplified and marked in code.
- AGPL libraries (`kerykeion` / `pyswisseph`): fine for personal/open-source use; evaluate for closed-source commercial use.
- Disclaimer: for traditional-culture research and entertainment only. Nothing here is a basis for real decisions.

## Tests

```bash
.venv/Scripts/python.exe -m pytest tests/ -q   # 70 tests, offline (fake LLM)
```

## License

[MIT](LICENSE)
