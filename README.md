# durable-agent

Your agent job crashed at step 47 of 50. Now what?

For most agent code, the answer is: start over. Re-fetch everything, re-run the model calls, re-send the messages, re-spend the money. Long agent runs fail for boring reasons, a deploy, a rate limit, a closed laptop lid, and the cost of failure is redoing all of it.

durable-agent is a small state machine that checkpoints every step to an append-only journal. Crash anywhere, resume from the exact step that never finished. Completed steps are never re-run; their outputs are restored from the journal.

```bash
python examples/research_pipeline.py
# starting fresh run (it will crash at step 3)
#   fetching sources...
#   extracting claims from 3 sources
#   verifying... CRASH (simulated)
# crashed: process died mid-step
# resume with: python examples/research_pipeline.py --resume 20261214-210815-f81071

python examples/research_pipeline.py --resume 20261214-210815-f81071
# resuming run 20261214-210815-f81071
#   verifying 14 claims...
#   writing report...
# done: completed (ran 2 steps, skipped 2 already done)
```

## How it works

A workflow is a list of named steps. Each step receives the shared context, the outputs of the steps before it, and returns a JSON-serialisable output.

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

The runner writes `step_started` to the journal before running a step and `step_completed`, with the output, after. Every append is flushed and fsynced, so the record survives the process. Resume replays the journal, rebuilds the context, and continues at the first unfinished step. Resuming a completed run is a no-op. Resuming with the wrong workflow raises instead of corrupting state.

Each step also gets an idempotency key derived from the run id and step name. Pass it to external APIs that accept one, because the one dangerous window in any system like this is a crash between doing the work and journaling it. The key is how the outside world deduplicates your retry.

Retries are per step and capped. A step that fails deterministically fails the run loudly with the traceback in the journal, instead of looping forever.

```bash
python durable.py runs            # list runs and their status
python durable.py status RUN_ID   # where exactly did it stop
```

## Honest limits

This is a single-machine journal, not Temporal. No distributed workers, no timers that survive a week, no exactly-once magic. If the crash lands between a step's side effect and its journal write, that step runs again on resume, which is why idempotency keys exist and why steps that send or spend should use them.

Steps must return JSON-serialisable output. That is a feature: if it cannot be journaled, it cannot be resumed, and the runner fails loudly instead of finding out after a crash.

Parallel branches are not supported yet. Steps run in order, which covers most agent pipelines and keeps the journal trivially replayable.

## Use it as an agent skill

```bash
/plugin marketplace add prajwalsinha-ai/durable-agent
/plugin install durable-agent@durable-agent
```

The skill teaches the checkpointing rules: journal before and after, never re-run completed steps, idempotency keys on anything that sends or spends, capped retries, torn journal lines.

## Files

- journal.py: append-only JSONL journal, state rebuilt from events
- machine.py: Step, Workflow, Runner with resume and retries
- durable.py: runs, status, demo commands
- examples/research_pipeline.py: crash and resume demo
- skills/durable-agent: the agent skill

## Tests

```bash
python -m pytest test_durable.py -v
```

Eight tests, including the ones that matter: crash then resume skips finished steps, torn journal line survives, resume of a completed run does nothing.
