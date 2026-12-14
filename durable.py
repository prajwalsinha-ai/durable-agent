"""Command line for durable-agent.

  python durable.py runs                  # list runs
  python durable.py status RUN_ID         # where did it stop
  python durable.py demo                  # crash + resume demo

Exit codes: 0 ok, 1 run failed or unknown, 2 usage error.
"""

import json
import os
import sys

from machine import Runner


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    journal_dir = os.environ.get("DURABLE_RUNS", ".durable-runs")
    runner = Runner(journal_dir)

    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0

    if argv[0] == "runs":
        for run_id in runner.journal.runs():
            status = runner.status(run_id)
            print("%s  %s  %s" % (run_id, status.get("workflow"),
                                  status["status"]))
        return 0

    if argv[0] == "status" and len(argv) == 2:
        status = runner.status(argv[1])
        print(json.dumps(status, indent=2))
        return 0 if status["status"] != "unknown" else 1

    if argv[0] == "demo":
        sys.path.insert(0, os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "examples"))
        import research_pipeline
        return research_pipeline.main()

    print("usage: durable.py runs | status RUN_ID | demo",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
