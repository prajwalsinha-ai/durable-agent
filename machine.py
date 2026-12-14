"""The state machine runner.

A workflow is a list of steps. Each step is a function that receives
the shared context (outputs of previous steps) and returns a JSON-
serialisable output. The runner journals step_started before running
a step and step_completed after, so a crash at any point leaves a
truthful record.

Resume is the whole point: point the runner at an existing run id
and it replays the journal, restores completed outputs into context
without re-running those steps, and continues at the first step that
never completed.
"""

import hashlib
import json
import traceback

from journal import Journal


class Step:
    def __init__(self, name, func, retries=0):
        self.name = name
        self.func = func
        self.retries = retries

    def idempotency_key(self, run_id):
        raw = "%s:%s" % (run_id, self.name)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]


class Workflow:
    def __init__(self, name, steps):
        self.name = name
        self.steps = steps
        names = [s.name for s in steps]
        if len(names) != len(set(names)):
            raise ValueError("step names must be unique: %s" % names)


class Runner:
    def __init__(self, journal_dir=".durable-runs"):
        self.journal = Journal(journal_dir)

    def run(self, workflow, run_id=None, context=None):
        """Run or resume. Same call either way; the journal decides
        what is already done."""
        run_id = run_id or self.journal.new_run_id()
        state = self.journal.state(run_id)
        context = dict(context or {})
        context.update(state["completed"])

        if not state["started"] and not state["completed"]:
            self.journal.append(run_id, {
                "event": "run_started", "workflow": workflow.name})
        elif state["workflow"] and state["workflow"] != workflow.name:
            raise ValueError(
                "run %s belongs to workflow %r, not %r"
                % (run_id, state["workflow"], workflow.name))

        if state["finished"]:
            return {"run_id": run_id, "status": "already_completed",
                    "context": context, "skipped": len(workflow.steps),
                    "ran": 0}

        skipped = 0
        ran = 0
        for step in workflow.steps:
            if step.name in state["completed"]:
                skipped += 1
                continue
            output = self._run_step(workflow, step, run_id, context)
            context[step.name] = output
            ran += 1

        self.journal.append(run_id, {"event": "run_completed"})
        return {"run_id": run_id, "status": "completed",
                "context": context, "skipped": skipped, "ran": ran}

    def _run_step(self, workflow, step, run_id, context):
        attempt = 0
        while True:
            attempt += 1
            self.journal.append(run_id, {
                "event": "step_started", "step": step.name,
                "attempt": attempt,
                "idempotency_key": step.idempotency_key(run_id)})
            try:
                output = step.func(context)
                json.dumps(output)  # must survive the journal
            except Exception as err:
                self.journal.append(run_id, {
                    "event": "step_failed", "step": step.name,
                    "attempt": attempt,
                    "error": "%s: %s" % (type(err).__name__, err),
                    "traceback": traceback.format_exc(limit=3)})
                if attempt > step.retries:
                    raise
                continue
            self.journal.append(run_id, {
                "event": "step_completed", "step": step.name,
                "attempt": attempt, "output": output})
            return output

    def status(self, run_id):
        state = self.journal.state(run_id)
        if not state["started"] and not state["completed"]:
            return {"run_id": run_id, "status": "unknown"}
        return {
            "run_id": run_id,
            "workflow": state["workflow"],
            "status": "completed" if state["finished"] else "in_progress",
            "completed_steps": sorted(state["completed"]),
            "failed_steps": state["failed"],
        }
