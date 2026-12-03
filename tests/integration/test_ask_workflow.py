"""/ask: the brain splits a request, arms do the parts, help each other, and the brain merges the reports."""
from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import select

from app.agents.central_coordinator import ask, rule_plan
from app.database import SessionLocal
from app.llm import MockLLMProvider
from app.models import AgentEvent, AskJob, AskSubtask, Notification, Opportunity, now
from app.orchestration import delegation
from app.orchestration.outbox import track_run
from conftest import drain_all, make_task


def finished(job_id):
    with SessionLocal() as s:
        job = s.get(AskJob, job_id)
        subs = s.scalars(select(AskSubtask).where(AskSubtask.job_id == job_id).order_by(AskSubtask.created_at)).all()
        return job, subs


def test_rule_plan_routes_by_keywords():
    assert [a for a, _ in rule_plan("what's due this week and any internships?")] == [
        "InternshipIntelligence", "DeadlineGuardian"]
    assert [a for a, _ in rule_plan("hello")] == ["AcademicIntelligence", "DeadlineGuardian"]


def test_brain_splits_work_and_arms_talk_to_each_other(db, user):
    db.add(Opportunity(user_id=user.id, canonical_url="https://x.example/swe", title="Software Engineering Intern",
                       organization="Google", location="Bengaluru", role_category="software",
                       cycle_season="Summer 2027", closing_date_utc=now() + timedelta(days=12),
                       source_portal="test", deduplication_hash="h1"))
    make_task(db, user, "DBMS assignment", end=now() + timedelta(days=10))
    db.commit()

    job = ask(db, user, "any software internships? what's due this week?", MockLLMProvider())
    drain_all()
    job, subs = finished(job.id)

    assert (job.status, job.plan_source) == ("done", "rules")
    assert {(s.agent, s.assigned_by) for s in subs} == {
        ("InternshipIntelligence", "CentralCoordinator"), ("DeadlineGuardian", "CentralCoordinator"),
        ("DeadlineGuardian", "InternshipIntelligence")}  # the last one went arm to arm
    ring = next(s for s in subs if s.assigned_by == "InternshipIntelligence")
    assert ring.status == "done" and "DBMS assignment" in ring.report_markdown
    assert "Google" in job.final_report and "(asked by InternshipIntelligence)" in job.final_report

    with SessionLocal() as s:
        depths = sorted(e.causation_depth for e in s.scalars(
            select(AgentEvent).where(AgentEvent.event_type == "SubtaskAssigned")))
        assert depths == [0, 0, 1]
        assert s.scalar(select(Notification).where(Notification.type == "ask_report")).body_markdown == job.final_report


def test_crashing_arm_does_not_stall_the_job(db, user, monkeypatch):
    def broken(session, ctx):
        raise RuntimeError("mailbox exploded")
    monkeypatch.setitem(delegation._handlers, "MailIntelligence", broken)

    job = ask(db, user, "anything in my email? what's due this week?", MockLLMProvider())
    drain_all()
    job, subs = finished(job.id)
    assert job.status == "done"
    mail = next(s for s in subs if s.agent == "MailIntelligence")
    assert mail.status == "failed" and "mailbox exploded" in mail.report_markdown
    assert next(s for s in subs if s.agent == "DeadlineGuardian").status == "done"


def test_llm_plan_is_used_and_bad_plans_fall_back(db, user):
    class Planner(MockLLMProvider):
        def __init__(self, plan):
            self.plan = plan

        def plan_subtasks(self, request):
            return self.plan

    good = ask(db, user, "grading?", Planner({"subtasks": [{"agent": "AcademicIntelligence",
                                                             "instruction": "grading policy"}]}))
    bad = ask(db, user, "grading?", Planner({"subtasks": [{"agent": "Hacker", "instruction": "rm -rf"}]}))
    drain_all()
    good, [sub] = finished(good.id)
    assert (good.plan_source, sub.instruction) == ("llm", "grading policy")
    assert finished(bad.id)[0].plan_source == "rules"


def test_delegation_past_the_depth_cap_fails_fast(db, user):
    job = AskJob(user_id=user.id, request_text="x", plan_source="rules")
    db.add(job)
    db.flush()
    with track_run(db, "InternshipIntelligence", "test") as run:
        sub = delegation.assign(db, run, job, "DeadlineGuardian", "check", parent=SimpleNamespace(causation_depth=2))
    assert sub.status == "failed" and "too deep" in sub.report_markdown


def test_ask_api(client):
    res = client.post("/api/v1/ask", json={"message": "what's due this week?"})
    assert res.status_code == 202
    job = res.json()
    assert job["status"] == "running" and [s["agent"] for s in job["subtasks"]] == ["DeadlineGuardian"]
    drain_all()
    done = client.get(f"/api/v1/ask/{job['id']}").json()
    assert done["status"] == "done" and "Nothing due" in done["final_report"]
    assert client.get("/api/v1/ask/nope").status_code == 404
    assert client.post("/api/v1/ask", json={"message": ""}).status_code == 422
