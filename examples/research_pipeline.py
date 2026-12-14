"""Demo workflow: a research pipeline that crashes on purpose.

  python examples/research_pipeline.py            # crashes at step 3
  python examples/research_pipeline.py --resume RUN_ID

The second run skips the finished steps and completes. That is the
entire pitch: a long agent job survives a crash, a deploy, or a
laptop lid closing, without redoing work or double-sending anything.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from machine import Runner, Step, Workflow

CRASH_FLAG = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          ".crashed-once")


def fetch_sources(ctx):
    print("  fetching sources...")
    return {"sources": ["paper-a", "paper-b", "paper-c"]}


def extract_claims(ctx):
    print("  extracting claims from %d sources"
          % len(ctx["fetch_sources"]["sources"]))
    return {"claims": 14}


def verify_claims(ctx):
    if not os.path.exists(CRASH_FLAG):
        open(CRASH_FLAG, "w").write("boom")
        print("  verifying... CRASH (simulated)")
        raise RuntimeError("process died mid-step")
    print("  verifying %d claims..." % ctx["extract_claims"]["claims"])
    return {"verified": 11, "rejected": 3}


def write_report(ctx):
    print("  writing report...")
    return {"report": "11 verified claims, 3 rejected"}


WORKFLOW = Workflow("research-pipeline", [
    Step("fetch_sources", fetch_sources),
    Step("extract_claims", extract_claims),
    Step("verify_claims", verify_claims),
    Step("write_report", write_report),
])


def main():
    runner = Runner(".durable-runs")
    if "--resume" in sys.argv:
        run_id = sys.argv[sys.argv.index("--resume") + 1]
        print("resuming run %s" % run_id)
    else:
        if os.path.exists(CRASH_FLAG):
            os.remove(CRASH_FLAG)
        run_id = None
        print("starting fresh run (it will crash at step 3)")
    try:
        result = runner.run(WORKFLOW, run_id=run_id)
    except RuntimeError as err:
        runs = runner.journal.runs()
        print("crashed: %s" % err)
        print("resume with: python examples/research_pipeline.py "
              "--resume %s" % runs[-1])
        return 1
    print("done: %s (ran %d steps, skipped %d already done)"
          % (result["status"], result["ran"], result["skipped"]))
    print("report:", result["context"]["write_report"]["report"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
