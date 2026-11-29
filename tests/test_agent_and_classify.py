import agent
import classify
from tests.fakes import FakeClient, response, text, tool_use

TASK = {"id": "t001", "category": "math", "question": "What is 17.5% of 2840?",
        "expected": "497", "match": "numeric", "expected_tool": "calculator"}


def test_agent_tool_then_answer():
    c = FakeClient([
        response([text("Let me compute."), tool_use("calculator", {"expression": "0.175*2840"})],
                 "tool_use"),
        response([text("The answer is 497.")]),
    ])
    run = agent.run_agent(TASK, "v1", client=c)
    assert run["status"] == "finished"
    assert run["final_answer"] == "The answer is 497."
    tool_steps = [s for s in run["steps"] if s["type"] == "tool"]
    assert tool_steps[0]["output"] == "497.0" and tool_steps[0]["error"] is False
    assert run["tokens"] == 30
    # the tool result was sent back to the model
    last_user = c.calls[1]["messages"][-1]
    assert last_user["content"][0]["type"] == "tool_result"


def test_agent_tool_error_does_not_crash():
    c = FakeClient([
        response([tool_use("calculator", {"expression": "1/0"})], "tool_use"),
        response([tool_use("nonexistent", {})], "tool_use"),
        response([text("I could not compute it.")]),
    ])
    run = agent.run_agent(TASK, "v1", client=c)
    errs = [s for s in run["steps"] if s["type"] == "tool"]
    assert all(s["error"] for s in errs)
    assert "ZeroDivisionError" in errs[0]["output"]
    assert c.calls[1]["messages"][-1]["content"][0]["is_error"] is True


def test_agent_step_limit(monkeypatch):
    monkeypatch.setattr(agent, "MAX_STEPS", 3)
    c = FakeClient([response([tool_use("calculator", {"expression": "1+1"})], "tool_use")] * 3)
    run = agent.run_agent(TASK, "v1", client=c)
    assert run["status"] == "step_limit"
    assert len(c.calls) == 3


def test_v2_validation_returns_helpful_error():
    out, err = agent.call_tool("calculator", {"expression": "17.5% * 2840"}, validate=True)
    assert err and "0.175" in out
    out, err = agent.call_tool("run_python", {"code": "x = 1"}, validate=True)
    assert err and "print" in out
    out, err = agent.call_tool("calculator", {"expression": "17 % 5"}, validate=True)
    assert not err and out == "2"


def test_versions_differ():
    assert agent.VERSIONS["v1"]["system"] != agent.VERSIONS["v2"]["system"]


def _run(answer, tools=(), status="finished"):
    steps = [{"step": 0, "type": "tool", "tool": t, "args": {}, "output": "", "error": False}
             for t in tools] + [{"step": 1, "type": "final", "text": answer}]
    return {"status": status, "final_answer": answer, "steps": steps}


def test_rules():
    assert classify.label_run(TASK, _run("497"))[0] == "success"
    assert classify.label_run(TASK, _run("500"))[0] == "no_tool"
    assert classify.label_run(TASK, _run("", status="step_limit"))[0] == "step_limit"


def test_judge_called_for_other_failures():
    c = FakeClient([response([text('{"label": "bad_args", "evidence": "used 0.15"}')])])
    label, ev = classify.label_run(TASK, _run("426", tools=["calculator"]), client=c)
    assert (label, ev) == ("bad_args", "used 0.15")


def test_judge_parse_errors():
    assert classify.parse_judge("not json")[0] == "other"
    assert classify.parse_judge('{"label": "made_up"}')[0] == "other"
    assert classify.parse_judge('```json\n{"label": "wrong_tool", "evidence": "x"}\n```') == ("wrong_tool", "x")
