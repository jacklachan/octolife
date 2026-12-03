# OctoLife update: you can now just ask it things

Hey team,

Big update on OctoLife. Until now each agent only did its own job in the background. Now you can talk to it
like an assistant. You type one request, the "brain" splits the work between the agents, they help each
other, and you get one answer back. Everything runs locally on a laptop.

It's on the `ask-the-brain` branch for now (PR #1). Please try it and tell me what breaks.

## The idea in one picture

Think of an octopus. Most of its neurons are in its arms, not its head. The arms do the work, they can
signal each other directly, and the brain just coordinates. That's exactly how this works:

```
                you: "any software internships I should apply to?"
                                   |
                                   v
                          +-----------------+
                          |   CENTRAL BRAIN |   splits the request into jobs
                          +-----------------+
                                   |
                                   v
                       +------------------------+
                       | Internship agent (arm) |   finds Google SWE intern, closes 15 Dec
                       +------------------------+
                                   |
                     asks directly, no brain involved
                                   v
                       +------------------------+
                       | Deadline Guardian (arm)|   "nothing else due in the 3 days before"
                       +------------------------+
                                   |
                                   v
                    brain merges both reports into one answer
```

That arm-to-arm step is our "nerve ring". It's the part that makes this bio-inspired and not just a
list of chatbots.

## Try it (2 minutes)

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"
.venv/Scripts/python -m app.cli --seed
.venv/Scripts/python -m app.cli "what's due this month, any ML internships, and what's in my email?"
```

`--seed` loads a sample email, a sample syllabus and a sample job feed, so you have something to ask
about. Run `.venv/Scripts/python -m app.cli` with no question for a chat mode. No server needed.

You'll see every handoff live in the terminal, like this:

```
[brain] planned with rules
  brain -> InternshipIntelligence: any software internships I should apply to?
  InternshipIntelligence reported back (done)
  InternshipIntelligence (arm to arm) -> DeadlineGuardian: What else is due before these closing dates: 2026-12-15T18:29:00+00:00
  DeadlineGuardian reported back (done)
```

## What happens when you ask something

1. **The brain makes a plan.** If the local model (Ollama, `qwen2.5:1.5b`) is on, the brain asks it to split
   the request into at most 4 jobs. The model can only pick from our 4 real agents, so it can't invent one.
   If there's no model, or it gives back a bad plan, the brain falls back to simple keyword matching
   ("internship" goes to the Internship agent, "due" goes to the Deadline Guardian, and so on).
2. **Each job goes to an agent.** Jobs travel as messages in the database queue we already had, so they get
   the same retries and logging as everything else.
3. **Agents can ask each other for help.** The Mail and Internship agents ask the Deadline Guardian what else
   is due around their deadlines. That goes straight from arm to arm.
4. **Every agent reports back.** The brain waits until every job is done, including the ones agents handed
   to each other.
5. **The brain writes one answer.** The model summarises all the reports. If the model is slow or down, you
   get the reports as they are, one heading per agent. You always get an answer.

## The four arms

| Agent | What it does when you ask | Who it asks for help |
|---|---|---|
| Mail | Looks at the latest 5 academic or career emails and the deadlines found in them | Deadline Guardian |
| Internship | Shows up to 5 open listings that match your words, closing soonest first | Deadline Guardian |
| Academic | Searches the uploaded syllabi and answers with an exact quote and its source | nobody |
| Deadline Guardian | Lists what's due today, this week or this month, plus any clashes. When another agent asks, checks what else is due in the 3 days before a deadline | nobody (no AI at all, pure rules) |

## Safety stuff (good for the viva)

- **No endless loops.** A request can only be passed along twice after the brain. After that it's stopped
  and logged, so two agents can't keep throwing work at each other forever.
- **One broken agent doesn't kill the answer.** If an agent crashes, only its part is marked failed (with the
  error), its changes are undone, and the brain still answers with what the others found.
- **Emails can't hijack the AI.** Reports quote emails and job posts, so they're passed to the model marked as
  untrusted. The model is told never to follow instructions inside them.
- **The deadline agent never uses AI.** Dates and clashes are pure code, so nothing gets made up.

## Where to find things

- `backend/app/orchestration/delegation.py` is where jobs get handed out and where arm-to-arm help happens
- `backend/app/agents/central_coordinator.py` is the brain (planning and merging the answer)
- `backend/app/agents/*.py` are the arms. Each one has an `answer_subtask` function at the bottom
- `backend/app/cli.py` is the terminal chat
- `tests/integration/test_ask_workflow.py` has the tests for all of this

Tests: 49 passing, 7 of them new.

There's also an API if anyone wants to build a frontend: `POST /api/v1/ask` with `{"message": "..."}`, then
check `GET /api/v1/ask/{id}` until `status` is `done`.

## Known issues (being honest)

- **The small local model is weak on CPU.** It once sent an internship question to the Deadline Guardian
  instead of the Internship agent. Writing the final summary also timed out after 120s on my laptop. The
  fallback kicked in and we still got an answer, just not a summarised one. A bigger model or a GPU should
  fix both.
- **Don't run the terminal chat and the server on the same database at the same time.** Both would pick up
  the same messages.
- **No web chat page yet.** Only the terminal and the API. Good task for whoever wants frontend.

## What I need from you

1. Pull the branch, run the 4 commands above and ask it a few things.
2. Leave comments on PR #1 if something's confusing or broken.
3. Tell me if you want to take the web chat page or the bigger-model testing.

Thanks!
Mohit
