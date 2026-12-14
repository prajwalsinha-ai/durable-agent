---
name: durable-agent
description: Make long agent workflows survive crashes. Use when building any multi-step agent job that takes minutes or longer, sends messages, spends money, or would be painful to restart from zero.
---

# Durable agent

A long agent run will crash eventually: deploy, rate limit, laptop
lid, OOM. Without checkpoints it restarts from zero and redoes work,
sometimes re-sending messages or re-spending money. With a journal,
it resumes from the exact step that never finished.

## Rules

- Break the job into named steps. Each step does one thing and
  returns a JSON-serialisable output.
- Journal step_started before the step, step_completed after, with
  fsync. The journal is the truth; memory is not.
- On resume, restore completed outputs from the journal. Never
  re-run a completed step.
- Give every step an idempotency key derived from run id and step
  name, and pass it to external APIs that accept one. The dangerous
  window is a crash between doing the work and journaling it; the
  key is how the outside world deduplicates the retry.
- Retries are for transient failures, with a small cap. A step that
  fails deterministically should fail the run loudly, not loop.
- A torn last journal line means a crash mid-write. Everything
  before it is still true; resume from there.

## Using this repo

```python
from machine import Runner, Step, Workflow

workflow = Workflow("research", [
    Step("fetch", fetch_sources),
    Step("verify", verify_claims, retries=2),
    Step("report", write_report),
])
runner = Runner(".durable-runs")
result = runner.run(workflow)                 # fresh run
result = runner.run(workflow, run_id=old_id)  # resume, same call
```

`python durable.py runs` lists runs, `status RUN_ID` shows where
one stopped.
