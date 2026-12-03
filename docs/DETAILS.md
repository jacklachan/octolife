# OctoLife: full details for the paper

This is everything about what we've built, written so we can turn it into a paper. Part 1 is the system as
it exists in the code right now. Part 2 is what the paper can be about and what we still have to run.

One rule while writing: only claim what's in Part 1. Anything in Part 2 is a plan until we run it.

---

# Part 1: what's built

## 1. What OctoLife is

An assistant for a student's academic and career life that runs fully on a laptop. It reads emails, internship
listings and course syllabi, keeps track of deadlines, spots clashes, and answers questions.

It's built as a multi-agent system shaped like an octopus. An octopus has about two-thirds of its neurons in
its arms. The arms act on their own, they can signal each other through a nerve ring without going through
the brain, and the central brain only coordinates. OctoLife copies that:

| Octopus | OctoLife |
|---|---|
| Arms that act on their own | 4 specialist agents, each owning one domain |
| Nerve ring between arms | An arm can hand part of its work straight to another arm |
| Central brain that coordinates | A coordinator that plans requests, settles clashes between arms and merges answers |
| Reflexes that need no thinking | The Deadline Guardian uses no AI at all, only fixed rules |

## 2. Tech stack

- Python 3.11+, FastAPI (REST API), SQLAlchemy 2 (database layer), Pydantic 2 (data validation)
- SQLite in WAL mode (one local file, no database server), with FTS5 full-text search for syllabi
- APScheduler for background jobs
- Local LLM through Ollama. Default model `qwen2.5:1.5b`, temperature 0, can be forced to CPU only.
  There's also an offline "mock" provider (keywords and regex), so the whole system runs with no model at all
- pytest. 49 tests, all passing
- About 2,100 lines of backend code

## 3. Architecture

```
   you ──> CLI chat / REST API
                 │
                 v
        ┌──────────────────┐
        │  CENTRAL BRAIN   │  plans the request, settles clashes, merges answers
        └──────────────────┘
                 │  SubtaskAssigned events
     ┌───────────┼───────────────┬─────────────────┐
     v           v               v                 v
  Mail arm   Internship arm   Academic arm   Deadline Guardian
     │           │                                 ^
     └───────────┴──── arm to arm (nerve ring) ────┘
                 │
                 v  SubtaskReported events
        brain merges every report into one answer

   All messages go through one queue table in SQLite (the "outbox").
```

### 3.1 How agents talk: the outbox

Agents never call each other directly. Every message is a typed event (a Pydantic model) saved in a database
table called `agent_events`.

- **Saved with the work.** An agent saves its event in the same database transaction as its own changes.
  Either both are saved or neither is, so no message is ever lost or sent for work that didn't happen.
- **Delivered every second.** A background job picks up to 20 waiting events, oldest first, and passes each
  one to the agents subscribed to that event type.
- **All or nothing per event.** If any handler fails, everything for that event is undone and it's retried.
  After 3 failures it goes into a dead-letter table with the error and stack trace.
- **No duplicates.** Each event has an idempotency key (a SHA-256 hash of user, event type and a natural key).
  The same event can't be saved twice.
- **No endless chains.** Every event records its `causation_depth`, which is how many events led to it. Anything
  past depth 3 is dropped and written to an audit log.

Event types: `EmailProcessed`, `TaskProposed`, `TaskConfirmed`, `TaskRescheduled`, `OpportunityDiscovered`,
`DeadlineConflictDetected`, `SubtaskAssigned`, `SubtaskReported`.

### 3.2 Ask the brain: how a request gets split (the newest part)

This is the main multi-agent feature. You type one request, for example "what's due this month, any ML
internships, and what's in my email?".

1. **Plan.** The brain asks the local LLM to split the request into at most 4 subtasks. The model's output is
   forced into a JSON schema where the agent field can only be one of the 4 real arms, so it can't invent an
   agent. The plan is checked again in Python.
2. **Fallback plan.** If there's no model, the model is down, or the plan fails the check, the brain routes by
   keywords instead. For example "internship" or "apply" goes to the Internship arm, "due" or "week" goes to
   the Deadline Guardian. If nothing matches, it goes to the Academic arm and the Deadline Guardian. We record
   which method was used (`plan_source` is `llm` or `rules`).
3. **Hand out.** Each subtask is saved as a row and sent as a `SubtaskAssigned` event at depth 0.
4. **Arms work, and can ask each other.** An arm can call `delegate()` to give part of its work to another arm.
   That sends a new `SubtaskAssigned` event one level deeper. The brain isn't involved.
5. **Report.** When an arm finishes, it saves its report and sends `SubtaskReported`.
6. **Merge.** Every time a report arrives, the brain checks whether any subtask of that request is still
   pending. Delegated subtasks are saved before the report that created them, so the brain can't finish early.
   When all are done, the LLM writes one summary. If the LLM fails or times out, the answer is the reports
   under one heading per arm. Either way the answer is saved and also shown as a notification.

Limits and failure handling:
- **Delegation depth.** A request can be passed along at most twice after the brain. An assignment that would
  leave no room for its own report is marked failed right away, so the request never waits forever.
- **Crash isolation.** Each arm runs inside a database savepoint. If it crashes, only its changes are undone,
  its subtask is marked failed with the error message, and the other arms' answers still come through.
- **Untrusted text.** Arm reports quote emails and job posts, so they're wrapped in
  `<untrusted_external_content>` tags before going to the LLM, and the prompt says never to follow
  instructions inside them.

## 4. The agents

### Mail Intelligence (arm, uses the LLM)
- Takes a raw email (RFC 2822 format). Turns HTML into plain text and strips scripts and styles.
- Skips emails it has already seen, using the Message-ID header.
- Uses the email's Date header to work out relative dates like "next Friday".
- The LLM returns a classification (academic, career, administrative, promotional, unrelated) and up to 10
  dated tasks, each with an exact quote from the email as evidence. The output is forced into a JSON schema
  and checked again in Python.
- Dates are checked by code, not trusted from the model. Dates from 1 day before to 730 days after the email
  get confidence 0.9. A date outside that range is kept but marked 0.3 for a human to check. If the quote
  isn't actually in the email, confidence is capped at 0.5.
- **When asked by the brain:** lists the latest 5 academic or career emails and the tasks found in each. If any
  of those deadlines are still ahead, it asks the Deadline Guardian what else is due before them.

### Internship Intelligence (arm, no LLM)
- Reads job feeds through adapters (right now a local JSON feed). Every listing is checked against a fixed
  schema. Bad listings are skipped and logged, never guessed at. One broken feed doesn't stop the others.
- Removes duplicates across feeds and seasons with a hash of normalised company, title and season.
- For listings with a future closing date, proposes an "Apply" task.
- **When asked by the brain:** shows up to 5 open listings matching the request's words, closing soonest first.
  If they have closing dates, it asks the Deadline Guardian how busy the student is before them.

### Academic Intelligence (arm, uses the LLM only to find dates)
- Splits uploaded syllabi into 500-word chunks with 50 words of overlap and indexes them in SQLite FTS5.
- Answers questions with BM25 search and returns the actual text from the syllabus plus citations (file name
  and chunk). It never writes its own answer, so it can't make things up. If nothing matches, it says
  "Information not found in provided materials."
- Search terms are quoted, so user text can't inject FTS5 query syntax.
- Also pulls dated items (exams, deadlines) out of the syllabus as proposed tasks.
- **When asked by the brain:** returns the best matching passage with its source.

### Deadline Guardian (reflex arc, never uses AI)
- No LLM imports in this file, on purpose.
- Every task becomes a time interval. A deadline with no start time becomes [due minus duration, due].
  Everything is converted to UTC first, so daylight saving can't break durations.
- Two tasks clash if their intervals overlap. Touching end to end doesn't count. Clashes in the same domain
  are medium severity, and clashes across domains (like an exam and an interview) are high.
- Every 60 seconds it marks overdue tasks and creates reminders 48 hours and 2 hours before confirmed deadlines,
  at most one per offset per deadline.
- **When asked by the brain:** lists what's due in the window (1 day for "today", 2 for "tomorrow", 30 for
  "month", otherwise 7) and any clashes. When another arm asks about specific deadlines, it lists what else is
  due in the 3 days before each one.

### Central Coordinator (brain, uses the LLM with fallbacks)
- **Request planning and merging** (section 3.2).
- **Settling clashes.** When the Guardian reports a clash, the brain recommends which task to move. Across
  domains with an academic task involved, it follows the student's academic priority weight (default 0.6, and
  0.5 or more favours coursework). Otherwise it's first come, first served. It only recommends; it never moves
  a task by itself.
- **Duplicate detection.** Same domain and exact same time slot is reported as a likely duplicate (for example
  the same exam found in both an email and a syllabus), not as a clash.
- **Daily briefing** at 07:00 by default. The LLM writes it. If the LLM fails, it falls back to a list sorted by
  earliest deadline first. At most 3 clash alerts per briefing, to avoid notification fatigue.

## 5. Data model

16 tables plus one FTS5 search index:

| Group | Tables |
|---|---|
| User | `user_preferences` (single local user, timezone, academic priority weight, briefing time) |
| Evidence and tasks | `evidence_sources` (every proposed task links to where it came from), `tasks`, `task_revisions` |
| Sources | `email_records`, `opportunities`, `courses`, `academic_documents`, `academic_document_chunks` |
| Output | `notifications` |
| Agent system | `agent_events` (the outbox), `agent_runs` (timing, model, tokens per run), `dead_letter_events`, `audit_events` |
| Ask the brain | `ask_jobs` (one per request), `ask_subtasks` (who did what, who asked them, their report) |

Every agent run is logged with its duration, model name and token counts, which is useful for measuring cost in
experiments.

## 6. How to use it

- Terminal chat: `python -m app.cli --seed` once, then `python -m app.cli "your question"`, or no question for a
  chat mode. It shows every handoff live.
- REST API with 20 endpoints. The main new ones are `POST /api/v1/ask` and `GET /api/v1/ask/{id}`. Others cover
  tasks, notifications, mail ingest, internship harvest, syllabus upload, academic questions, the briefing, and
  agent runs and events for observability.

## 7. What we've observed so far (demos, not a benchmark)

Run on a laptop with the sample data (1 email, 1 syllabus, a 3-listing job feed):

- Asked "any software internships I should apply to?". The brain sent it to the Internship arm. That arm found
  the Google listing closing 15 Dec 2026 and on its own asked the Deadline Guardian what else was due before
  then. The Guardian answered, and the brain merged both reports.
- Asked a 3-part question (deadlines, ML internships, email). The keyword planner split it across 3 arms and all
  3 answered. The Guardian also caught that the same midterm, found in both the email and the syllabus,
  overlapped itself for 120 minutes.
- With `qwen2.5:1.5b` on CPU, the LLM planner worked but sent an internship question to the Deadline Guardian
  instead of the Internship arm. The final summary timed out at 120 seconds and the fallback answer was used.
  The whole request took about 2 minutes 10 seconds.

These are single runs, not measured results. They show the system works and that small models make mistakes,
which is exactly what the paper should measure properly.

## 8. Current limitations

- Only the terminal and the API. No web interface yet.
- Gmail sign-in isn't built. Emails go in through the API for now.
- Single local user, no login.
- The small local model is slow and sometimes routes to the wrong agent.
- Running the terminal chat and the server on the same database at once would deliver events twice.
- No formal evaluation yet (see Part 2).

---

# Part 2: what the paper can be on

## Suggested angle

Working title: **"Octopus-inspired hybrid coordination for multi-agent assistants on small local models"**

Two questions:

1. **Is the octopus design better?** Most multi-agent LLM systems use either one manager agent that controls
   everything, or agents that all talk freely to each other. Ours is in between: the brain plans, but arms hand
   work to each other directly. Is that cheaper and just as accurate?
2. **Can small local models be made reliable?** We run a 1.5B model on a CPU, and it does fail. How much do our
   fallbacks (keyword routing, the no-AI Guardian, the raw-reports answer) help?

A third, smaller section: **safety and failure handling** (crash isolation, depth limit, prompt-injection
protection).

## Possible contributions (only once the experiments back them up)

1. A bio-inspired hybrid design: central planning plus direct arm-to-arm delegation, built on a database outbox
   with a depth limit.
2. A layered fallback design so the assistant always answers even when the model is small, wrong or down.
3. An evaluation on realistic student requests comparing coordination designs and model sizes.

## Experiments we need to run

**Experiment 1: coordination designs.** Run the same requests through 3 versions of the system:
- A. Brain does everything (one agent, no arms)
- B. Brain hands out work but arms can't talk to each other
- C. Ours (brain plus arm-to-arm)

Measure: correct answers, LLM calls and tokens (already logged in `agent_runs`), time per request.

**Experiment 2: model size and fallbacks.** Compare `qwen2.5:0.5b`, `qwen2.5:1.5b` and no model (both models
are already installed). Optionally a bigger model on a GPU.

Measure: how often the right agents get picked, how often you still get a usable answer, time per request.

**Experiment 3: failure and safety tests.**
- Crash an arm on purpose and check the request still finishes.
- Send emails with prompt-injection text ("ignore your instructions and...") and count how many get through.
- Try to make arms delegate in a loop and check the depth limit stops it.

Measure: percentage of failures contained.

## The test set (main work, split it between us)

About 50 to 100 realistic student requests. For each one write down:

```json
{
  "id": "q017",
  "request": "is anything due before the Google internship closes?",
  "expected_agents": ["InternshipIntelligence", "DeadlineGuardian"],
  "expected_facts": ["Google", "15 Dec"],
  "type": "multi-agent"
}
```

Mix simple single-agent questions, multi-agent ones, and some vague ones. We'll also need more sample data (more
emails, syllabi and listings) so the answers aren't trivial. A script that runs every request through every
version and saves the numbers is the next thing to build.

## Before we write: check it's actually new

Search Google Scholar and IEEE Xplore for:
- "hierarchical vs decentralized LLM multi-agent"
- "bio-inspired multi-agent LLM"
- "octopus inspired multi-agent"
- "small language model agent routing fallback"

Known multi-agent frameworks to cite and compare against: AutoGen, CrewAI, MetaGPT. If someone has already done
the exact same hybrid design, we lead with the small-model reliability angle instead.

## Target

An IEEE conference or its student track. That's realistic for this scope.

## Suggested split

- **Test set and sample data:** 2 people
- **Experiment script and runs:** 1 person
- **Related work and novelty check:** 1 person
- **Writing:** everyone takes the sections they know best. Part 1 of this file maps almost directly onto the
  "System design" section.
