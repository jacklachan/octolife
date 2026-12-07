"""Benchmark world: one student's emails, syllabi, internship feed and personal tasks.

Every date is relative to `base` (tomorrow 00:00 in Asia/Kolkata), so the same questions have the same
answers whatever day the benchmark runs. Ingestion always uses the offline mock extractor, so every model
and topology is evaluated on an identical database.
"""
import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app.agents import academic_intel, internship_intel, mail_intel
from app.agents.deadline_guardian import normalize_interval
from app.database import SessionLocal
from app.llm import MockLLMProvider
from app.models import Task, ensure_user, now
from app.orchestration.outbox import drain

IST = ZoneInfo("Asia/Kolkata")


def base_date() -> datetime:
    today = now().astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    return today + timedelta(days=1)


def day(base, k: int) -> str:
    """'Dec 10, 2026' for base + k days: a format the extractor (and a human) reads unambiguously."""
    d = base + timedelta(days=k)
    return f"{d:%b} {d.day}, {d.year}"


def emails(base) -> list[tuple[str, str, str, str]]:
    """(sender, subject, body, message_id). Five actionable mails, two noise mails."""
    return [
        ("prof.rao@college.example.edu", "CS410 quiz 2",
         f"Hi all,\nThe CS410 quiz 2 is on {day(base, 2)}, 10am - 11am in Room 101.\nBring your ID card.", "q2"),
        ("placement-cell@college.example.edu", "Microsoft technical interview",
         f"Dear student,\nYour technical interview with Microsoft is on {day(base, 2)}, 10:30am - 11:30am.\n"
         "Join from the placement lab link.", "msft"),
        ("prof.iyer@college.example.edu", "OS lab record",
         f"The OS lab record submission is due {day(base, 3)}, 11pm.\nLate records lose marks.", "oslab"),
        ("prof.menon@college.example.edu", "Linear Algebra assignment 4",
         f"The Linear Algebra assignment 4 is due {day(base, 1)}, 9am.\nSubmit on the portal.", "la4"),
        ("events@college.example.edu", "Smart India Hackathon",
         f"Applications for the Smart India Hackathon close {day(base, 9)}, 11pm.\nForm teams of six.", "sih"),
        ("store@hoodies.example.com", "Weekend sale", "Flat 50% off on hoodies this weekend. Unsubscribe anytime.",
         "promo"),
        ("library@college.example.edu", "Library reminder", "Please return your library books by Jan 15, 2027.",
         "lib"),
    ]


def syllabi(base) -> list[tuple[str, str, str, str]]:
    """(filename, course_code, title, text). Each fits in one 500-word chunk."""
    return [
        ("cs410.md", "CS410", "Database Systems",
         "# CS410 Database Systems\nInstructor: Prof. Rao.\nTextbook: Silberschatz, Database System Concepts.\n"
         "Grading: assignments 30%, midterm 30%, final 40%.\nLate penalty: 10% per day.\n"
         f"Midterm exam: {day(base, 13)}, 2pm - 4pm in Hall B.\nOffice hours: Tuesdays 3pm in Room 204."),
        ("cs420.md", "CS420", "Operating Systems",
         "# CS420 Operating Systems\nInstructor: Prof. Iyer.\nTextbook: Galvin, Operating System Concepts.\n"
         "Grading: labs 25%, quizzes 15%, end-semester exam 60%.\n"
         "Attendance: minimum 75% attendance is required to sit the end-semester exam.\n"
         f"End-semester exam: {day(base, 24)}, 9am - 12pm.\nLab sessions are held on Thursdays."),
        ("ma201.md", "MA201", "Linear Algebra",
         "# MA201 Linear Algebra\nInstructor: Prof. Menon.\nTextbook: Gilbert Strang, Introduction to Linear Algebra.\n"
         "Grading: quizzes 20%, assignments 20%, final 60%.\nCalculators are not allowed in exams.\n"
         f"Quiz 1: {day(base, 4)}, 9am - 10am.\nOffice hours: Fridays 11am in Room 310."),
    ]


def listings(base) -> list[dict]:
    def closes(k):
        return (base + timedelta(days=k, hours=23, minutes=59)).isoformat()
    rows = [
        ("Google", "Software Engineering Intern", "Bengaluru", "software", closes(11)),
        ("Microsoft", "Software Engineering Intern", "Hyderabad", "software", closes(20)),
        ("NVIDIA", "Deep Learning Intern", "Pune", "ai_ml", closes(4)),
        ("Acme Robotics", "ML Research Intern", "Remote", "ai_ml", None),
        ("Flipkart", "Data Science Intern", "Bengaluru", "data", closes(16)),
        ("Zerodha", "Backend Engineering Intern", "Bengaluru", "software", closes(40)),
        ("Razorpay", "Frontend Engineering Intern", "Bengaluru", "software", closes(-3)),  # already closed
        ("Atlassian", "Site Reliability Engineering Intern", "Bengaluru", "devops", closes(12)),
    ]
    return [{"organization": org, "title": title, "url": f"https://jobs.example.com/{org.split()[0].lower()}",
             "cycle_season": "Summer 2027", "location": loc, "role_category": role,
             "closing_date": close, "source_portal": "benchmark"} for org, title, loc, role, close in rows]


def manual_tasks(base) -> list[tuple[str, str, int, int, int, int]]:
    """(title, domain, day, start_hour, end_hour, end_minute) the student entered by hand."""
    return [
        ("Gym membership renewal", "personal", 0, 17, 18, 0),
        ("Project review with guide", "academic", 1, 15, 16, 0),
        ("DBMS project report", "academic", 10, 16, 17, 0),
        ("Mock interview practice", "career", 10, 18, 19, 0),
    ]


def build(workdir: Path) -> dict:
    """Seed the current database (init_engine first). Returns counts for the paper."""
    base, llm = base_date(), MockLLMProvider()
    feed = workdir / "feed.json"
    feed.write_text(json.dumps(listings(base)), encoding="utf-8")
    with SessionLocal() as s:
        user = ensure_user(s)
        for i, (sender, subject, body, mid) in enumerate(emails(base)):
            sent = base - timedelta(days=1) + timedelta(minutes=i)  # later in the list = newer
            raw = (f"From: {sender}\nTo: student@college.example.edu\nSubject: {subject}\n"
                   f"Date: {format_datetime(sent)}\nMessage-ID: <{mid}@bench>\n\n{body}\n")
            mail_intel.ingest_email(s, user, raw, llm)
        for filename, code, title, text in syllabi(base):
            academic_intel.ingest_document(s, user, filename, text, code, "Odd 2026", llm, title)
        internship_intel.harvest(s, user, [internship_intel.JsonFeedAdapter(str(feed))])
        for title, domain, k, h1, h2, m2 in manual_tasks(base):
            d = base + timedelta(days=k)
            start, end = normalize_interval(d.replace(hour=h2, minute=m2), d.replace(hour=h1), 60)
            s.add(Task(user_id=user.id, title=title, domain=domain, status="confirmed", due_datetime_utc=end,
                       scheduled_start_utc=start, scheduled_end_utc=end, user_confirmed_at=now()))
        s.commit()
        tasks = s.query(Task).count()
    while drain(SessionLocal):
        pass
    return {"base": base.isoformat(), "emails": len(emails(base)), "syllabi": len(syllabi(base)),
            "listings": len(listings(base)), "manual_tasks": len(manual_tasks(base)), "tasks_total": tasks}
