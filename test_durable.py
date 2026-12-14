"""Tests for durable-agent. The crash tests are the point."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from journal import Journal
from machine import Runner, Step, Workflow


def make_workflow(calls, fail_at=None):
    def step(name):
        def func(ctx):
            calls.append(name)
            if fail_at == name:
                raise RuntimeError("boom at %s" % name)
            return {"did": name}
        return func
    return Workflow("test-flow", [
        Step("one", step("one")),
        Step("two", step("two")),
        Step("three", step("three")),
    ])


def test_happy_path(tmp_path):
    calls = []
    runner = Runner(str(tmp_path))
    result = runner.run(make_workflow(calls))
    assert result["status"] == "completed"
    assert result["ran"] == 3 and result["skipped"] == 0
    assert calls == ["one", "two", "three"]
    assert result["context"]["three"] == {"did": "three"}


def test_crash_then_resume_skips_finished_steps(tmp_path):
    calls = []
    runner = Runner(str(tmp_path))
    with pytest.raises(RuntimeError):
        runner.run(make_workflow(calls, fail_at="two"),
                   run_id="run-1")
    assert calls == ["one", "two"]

    calls.clear()
    result = runner.run(make_workflow(calls), run_id="run-1")
    assert result["status"] == "completed"
    assert result["skipped"] == 1 and result["ran"] == 2
    # Step one never ran again. Its output came from the journal.
    assert calls == ["two", "three"]
    assert result["context"]["one"] == {"did": "one"}


def test_resume_completed_run_is_noop(tmp_path):
    calls = []
    runner = Runner(str(tmp_path))
    runner.run(make_workflow(calls), run_id="run-2")
    calls.clear()
    result = runner.run(make_workflow(calls), run_id="run-2")
    assert result["status"] == "already_completed"
    assert calls == []


def test_retries_then_succeeds(tmp_path):
    attempts = {"n": 0}

    def flaky(ctx):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise RuntimeError("not yet")
        return {"ok": True}

    runner = Runner(str(tmp_path))
    workflow = Workflow("flaky-flow", [Step("flaky", flaky, retries=2)])
    result = runner.run(workflow)
    assert result["status"] == "completed"
    assert attempts["n"] == 3


def test_torn_journal_line_survives(tmp_path):
    journal = Journal(str(tmp_path))
    journal.append("run-3", {"event": "run_started",
                             "workflow": "test-flow"})
    journal.append("run-3", {"event": "step_completed", "step": "one",
                             "output": {"did": "one"}})
    # Simulate a crash halfway through writing the next event.
    with open(journal.path_for("run-3"), "a") as f:
        f.write('{"event": "step_completed", "step": "tw')
    state = journal.state("run-3")
    assert state["completed"] == {"one": {"did": "one"}}
    assert state["finished"] is False


def test_wrong_workflow_rejected(tmp_path):
    runner = Runner(str(tmp_path))
    runner.run(make_workflow([]), run_id="run-4")
    other = Workflow("other-flow", [Step("x", lambda ctx: {})])
    with pytest.raises(ValueError):
        runner.run(other, run_id="run-4")


def test_status_reports_progress(tmp_path):
    runner = Runner(str(tmp_path))
    with pytest.raises(RuntimeError):
        runner.run(make_workflow([], fail_at="three"), run_id="run-5")
    status = runner.status("run-5")
    assert status["status"] == "in_progress"
    assert status["completed_steps"] == ["one", "two"]
    assert "three" in status["failed_steps"]
    assert runner.status("nope")["status"] == "unknown"


def test_non_serialisable_output_fails_loudly(tmp_path):
    runner = Runner(str(tmp_path))
    workflow = Workflow("bad-flow",
                        [Step("bad", lambda ctx: {"x": object()})])
    with pytest.raises(TypeError):
        runner.run(workflow)
