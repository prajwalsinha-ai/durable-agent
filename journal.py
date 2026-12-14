"""The journal: an append-only record of everything a run did.

Durability comes from one boring rule: write down what you are about
to do, and what happened, before moving on. If the process dies, the
journal is the truth. Resume reads it, skips finished steps, and
continues from the exact step that never completed.

Each run is one JSONL file. Events: run_started, step_started,
step_completed, step_failed, run_completed. Every step carries an
idempotency key, so a step that completed is never run twice, even
if the crash happened between doing the work and recording it... that
last window is the honest limit of any system like this, and the
README says so.
"""

import json
import os
import time
import uuid


class Journal:
    def __init__(self, directory):
        self.directory = directory
        os.makedirs(directory, exist_ok=True)

    def path_for(self, run_id):
        return os.path.join(self.directory, run_id + ".jsonl")

    def new_run_id(self):
        return time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]

    def append(self, run_id, event):
        event = dict(event)
        event.setdefault("ts", time.time())
        with open(self.path_for(run_id), "a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def events(self, run_id):
        path = self.path_for(run_id)
        if not os.path.exists(path):
            return []
        events = []
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    # A torn final line is what a crash mid-write
                    # looks like. Everything before it is still true.
                    break
        return events

    def runs(self):
        if not os.path.isdir(self.directory):
            return []
        return sorted(
            name[:-6] for name in os.listdir(self.directory)
            if name.endswith(".jsonl"))

    def state(self, run_id):
        """Rebuild run state from the journal alone."""
        completed = {}
        failed = {}
        started = []
        finished = False
        workflow = None
        for event in self.events(run_id):
            kind = event.get("event")
            if kind == "run_started":
                workflow = event.get("workflow")
            elif kind == "step_started":
                started.append(event["step"])
            elif kind == "step_completed":
                completed[event["step"]] = event.get("output")
                failed.pop(event["step"], None)
            elif kind == "step_failed":
                failed[event["step"]] = event.get("error")
            elif kind == "run_completed":
                finished = True
        return {
            "run_id": run_id,
            "workflow": workflow,
            "completed": completed,
            "failed": failed,
            "started": started,
            "finished": finished,
        }
