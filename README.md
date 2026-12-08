# OctoLife

New here? Follow [SETUP.md](SETUP.md).

Octopus-inspired multi-agent assistant for a student's academic and career life.
Like an octopus, most of the thinking happens in the arms: four specialist agents work on their own,
and the central coordinator only steps in when two arms collide.

| Agent | Octopus part | What it does | LLM? |
|---|---|---|---|
| Mail Intelligence | arm | Reads emails, extracts dated commitments, proposes tasks | yes (sandboxed) |
| Internship Intelligence | arm | Reads job feeds, dedupes across feeds/seasons, proposes "Apply" tasks | no |
| Academic Intelligence | arm | Indexes syllabi in SQLite FTS5, answers only with verbatim citations | yes (sandboxed) |
| Deadline Guardian | reflex arc | Interval-overlap conflicts, reminders, overdue marking | **never** |
| Central Coordinator | central brain | Splits your requests across the arms and merges their reports; arbitrates cross-domain conflicts; writes the daily briefing | yes, with rule-based fallback |

Agents talk only through typed events in a database outbox (`agent_events`), drained every second.
Every event carries a `causation_depth`; anything past depth 3 is dropped and audited (no runaway loops).

```
email ──> Mail agent ──TaskProposed──> Deadline Guardian ──DeadlineConflictDetected──> Coordinator ──> notification
                                         (depth 0)                  (depth 1)
```

## Ask it to do something

You talk to one agent, the central brain. It splits your request into subtasks, hands each to an arm,
and the arms can pass part of their work straight to another arm (the octopus nerve ring) without going
back through the brain. When every arm has reported, the brain merges the reports into one answer.

```
you: "any software internships I should apply to?"
  brain -> InternshipIntelligence           finds the Google listing, closes 15 Dec
  InternshipIntelligence -> DeadlineGuardian   (arm to arm) "what else is due before 15 Dec?"
  DeadlineGuardian -> reports               "nothing else due in the 3 days before, a good window"
brain: merged answer
```

```bash
.venv/Scripts/python -m app.cli --seed     # once: load the sample email, syllabus and job feed
.venv/Scripts/python -m app.cli "what's due this month, any ML internships, and what's in my email?"
.venv/Scripts/python -m app.cli            # interactive chat
```

The CLI runs the agents in its own process, so no server is needed (don't point it at the same database
as a running server). Over HTTP: `POST /api/v1/ask {"message": "..."}` returns the job with its plan,
then poll `GET /api/v1/ask/{id}` until `status` is `done`.

How the work is split:
- **Planning:** with `LLM_PROVIDER=ollama` the brain asks the local model for a plan, constrained to a JSON
  schema whose `agent` field is an enum of the four arms. With the mock provider, or if the model's plan is
  invalid or Ollama is down, it routes by keywords (`plan_source` says which).
- **Each hop is an outbox event** (`SubtaskAssigned` / `SubtaskReported`), so delivery, retries and audit are
  the same as the rest of the system. The depth cap stops delegation chains: an arm asked for help
  can't hand the work on forever.
- **A crashing arm doesn't stall the job:** its writes roll back, its part is marked failed with the error,
  and the brain still answers with what the other arms found.
- **Merging:** the LLM summarises the arm reports (wrapped as untrusted, since they quote emails and job
  feeds); if it fails or times out, the answer is the reports under one heading per arm.

| Arm | What it does with a subtask | Asks another arm? |
|---|---|---|
| Mail | Recent academic/career mail and the tasks found in it | Deadline Guardian, about upcoming email deadlines |
| Internship | Open listings matching your words, soonest closing first | Deadline Guardian, about your load before closing dates |
| Academic | Searches indexed syllabi, answers with a verbatim citation | no |
| Deadline Guardian | What's due in the window (today / week / month) and clashes; or, when another arm asks, what competes with given deadlines | never (deterministic, no LLM) |

## Run it

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"
.venv/Scripts/python -m pytest
```

```bash
cp .env.example .env
.venv/Scripts/uvicorn app.main:app --app-dir backend --workers 1
```

By default it uses the offline mock LLM. To use a local model, set `LLM_PROVIDER=ollama` in `.env`
(default model `qwen2.5:1.5b`, `OLLAMA_NUM_GPU=0` forces CPU). Output is constrained to the extraction
JSON schema and validated again in Python; if Ollama is down, ingest endpoints return 503 and store
nothing, and the briefing falls back to the rule-based agenda.

Then open http://127.0.0.1:8000/docs. Try in order:
1. `POST /api/v1/mail/ingest` with the contents of `samples/midterm.eml` as `{"raw": "..."}`
2. `POST /api/v1/tasks` with a career task overlapping Nov 15 14:00-16:00 UTC
3. wait a second, then `GET /api/v1/notifications` for the conflict and its recommendation
4. `POST /api/v1/opportunities/harvest`, `POST /api/v1/courses/upload`, `POST /api/v1/academic/query`, `GET /api/v1/dashboard/briefing`

## Layout

```
backend/app/
  agents/          one file per agent + base.py (shared "evidence -> proposed task" step)
  orchestration/   contracts.py (event types), outbox.py (emit/drain/telemetry), delegation.py (/ask subtasks,
                   arm-to-arm hand-off), scheduler.py
  cli.py           terminal chat with the central brain
  llm.py           provider interface, untrusted-content sandbox, output schema, offline mock
  models.py        SQLAlchemy models (ARCHITECTURE.md 6.3)
  api.py           REST endpoints (ARCHITECTURE.md 9.1)
tests/unit, tests/integration
samples/           an email, a job feed, a syllabus
```

## Not built yet (checklist IDs)

- Hosted LLM providers (OpenAI/Anthropic): `mock` and local `ollama` are wired. Add a class implementing `LLMProvider` in `llm.py`.
- Gmail OAuth + sync (TSK-026..028), AES token encryption (TSK-051): emails come in through `/mail/ingest` for now.
- Alembic migrations (TSK-009): tables are created with `create_all`.
- Auth (single local user), log secret-masking filter (TSK-005), LLM budget cap (TSK-053).
- PDF upload (Markdown/plain text only), eligibility filtering of listings, RSS adapter.
- React frontend (Phase 7) and the research harness (Phase 9).
