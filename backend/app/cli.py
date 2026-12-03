"""Talk to OctoLife from the terminal: you ask the central brain, it splits the work across the arms,
they help each other, and the merged answer comes back.

    python -m app.cli --seed                      # load the sample email, syllabus and job feed once
    python -m app.cli "what's due this week and any internships?"
    python -m app.cli                             # interactive chat

Runs the agents in this process, so you don't need the server. Don't run it against the same database
as a running server: both would deliver the same outbox events.
"""
import argparse
import time
from pathlib import Path

from sqlalchemy import select

import app.agents  # noqa: F401  registers the arms
from app.agents import academic_intel, internship_intel, mail_intel
from app.agents.central_coordinator import AGENT as BRAIN, ask
from app.config import settings
from app.database import SessionLocal, init_engine
from app.llm import get_llm
from app.models import AskJob, AskSubtask, ensure_user
from app.orchestration.outbox import drain

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def seed() -> None:
    llm = get_llm()
    with SessionLocal() as s:
        user = ensure_user(s)
        mail_intel.ingest_email(s, user, (SAMPLES / "midterm.eml").read_text(encoding="utf-8"), llm)
        academic_intel.ingest_document(s, user, "syllabus.md", (SAMPLES / "syllabus.md").read_text(encoding="utf-8"),
                                       "CS410", "Fall 2026", llm, "Database Systems")
        found = internship_intel.harvest(s, user, [internship_intel.JsonFeedAdapter(str(SAMPLES / "jobs.json"))])
    while drain(SessionLocal):
        pass
    print(f"Seeded: 1 email, 1 syllabus, {len(found)} new internship listing(s).")


def run(message: str, timeout: float = 300) -> AskJob:
    """Ask, then deliver outbox events here until the brain has merged every arm's report."""
    with SessionLocal() as s:
        job = ask(s, ensure_user(s), message, get_llm())
    print(f"\n[brain] planned with {job.plan_source}")
    seen, give_up = set(), time.monotonic() + timeout
    while True:
        drain(SessionLocal)
        with SessionLocal() as s:
            job = s.get(AskJob, job.id)
            for sub in s.scalars(select(AskSubtask).where(AskSubtask.job_id == job.id).order_by(AskSubtask.created_at)):
                if (sub.id, "assigned") not in seen:
                    seen.add((sub.id, "assigned"))
                    hop = "brain" if sub.assigned_by == BRAIN else f"{sub.assigned_by} (arm to arm)"
                    print(f"  {hop} -> {sub.agent}: {sub.instruction}")
                if sub.status != "pending" and (sub.id, "done") not in seen:
                    seen.add((sub.id, "done"))
                    print(f"  {sub.agent} reported back ({sub.status})")
        if job.status == "done":
            print("\n" + job.final_report + "\n")
            return job
        if time.monotonic() > give_up:
            print(f"\nStill working after {timeout:.0f}s; check GET /api/v1/ask/{job.id} later.")
            return job
        time.sleep(0.2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask OctoLife's central brain.")
    parser.add_argument("message", nargs="*", help="what you want done; leave empty for interactive chat")
    parser.add_argument("--seed", action="store_true", help="load the sample email, syllabus and job feed")
    args = parser.parse_args()
    init_engine(settings.database_url)
    if args.seed:
        seed()
    if args.message:
        run(" ".join(args.message))
    elif not args.seed:
        print("OctoLife: ask me anything about your deadlines, mail, courses or internships. Empty line quits.")
        try:
            while message := input("you> ").strip():
                run(message)
        except (EOFError, KeyboardInterrupt):
            pass


if __name__ == "__main__":
    main()
