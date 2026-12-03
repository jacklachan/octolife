"""Work-splitting for /ask jobs. The brain assigns subtasks to arms; an arm can hand part of its work to
another arm directly (the octopus nerve ring) without going back through the brain. Every hop is a
SubtaskAssigned event in the outbox, so the existing depth cap (MAX_EVENT_DEPTH) stops runaway chains.
"""
import logging
from dataclasses import dataclass, field

from app.models import AgentEvent, AskJob, AskSubtask, UserPreferences, now
from app.orchestration.contracts import MAX_EVENT_DEPTH, SubtaskAssigned, SubtaskReported
from app.orchestration.outbox import emit, subscribe

log = logging.getLogger(__name__)
_handlers = {}  # agent name -> fn(session, ctx) -> report markdown


def arm(agent: str):
    """Register what an arm does when it is handed a subtask."""
    def register(fn):
        _handlers[agent] = fn
        return fn
    return register


def assign(session, run, job: AskJob, agent: str, instruction: str, parent: AgentEvent | None = None) -> AskSubtask:
    """Stage a subtask + its event in the caller's transaction. Over the depth budget it is failed at once,
    so the job can still finish instead of waiting on work that will never run."""
    sub = AskSubtask(job_id=job.id, agent=agent, instruction=instruction, assigned_by=run.agent_name)
    session.add(sub)
    session.flush()
    # the report is one hop deeper than the assignment, so an assignment at the cap could never report back
    too_deep = parent is not None and parent.causation_depth + 1 >= MAX_EVENT_DEPTH
    if too_deep or emit(session, run, SubtaskAssigned, job.user_id, natural_key=sub.id, parent=parent,
                        job_id=job.id, subtask_id=sub.id, agent=agent, instruction=instruction) is None:
        sub.status, sub.finished_at = "failed", now()
        sub.report_markdown = "Not run: delegation chain too deep."
    return sub


@dataclass
class ArmContext:
    session: object
    run: object
    event: AgentEvent
    job: AskJob
    subtask: AskSubtask
    user: UserPreferences
    delegated: list = field(default_factory=list)

    @property
    def instruction(self) -> str:
        return self.subtask.instruction

    def delegate(self, agent: str, instruction: str) -> AskSubtask:
        """Nerve ring: ask another arm for help. Its report goes straight into the same job."""
        sub = assign(self.session, self.run, self.job, agent, instruction, parent=self.event)
        self.delegated.append(sub)
        return sub


@subscribe("SubtaskAssigned", agent="Arm")
def on_assigned(session, run, event) -> None:
    payload = event.payload_json
    sub = session.get(AskSubtask, payload["subtask_id"])
    if sub is None or sub.status != "pending":
        return  # already handled: re-delivery is a no-op
    run.agent_name = sub.agent  # record the run under the arm that actually did the work
    job = session.get(AskJob, sub.job_id)
    ctx = ArmContext(session, run, event, job, sub, session.get(UserPreferences, job.user_id))
    handler = _handlers.get(sub.agent)
    try:
        with session.begin_nested():  # a crashing arm loses only its own writes, the job carries on
            if handler is None:
                raise LookupError(f"no arm called {sub.agent}")
            report = handler(session, ctx)
        ok = True
    except Exception as exc:
        log.warning("arm %s failed subtask %s: %s", sub.agent, sub.id, exc)
        report, ok = f"Could not finish this part ({exc}).", False
    sub.status, sub.report_markdown, sub.finished_at = ("done" if ok else "failed"), report, now()
    emit(session, run, SubtaskReported, job.user_id, natural_key=sub.id, parent=event,
         job_id=job.id, subtask_id=sub.id, agent=sub.agent, ok=ok)
