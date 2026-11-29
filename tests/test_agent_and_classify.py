import agent
import classify
from tests.fakes import FakeClient, response, text, tool_use

TASK = {"id": "t001", "category": "math", "question": "What is 17.5% of 2840?",
        "expected": "497", "match": "numeric", "expected_tool": "calculator"}


def test_agent_tool_then_answer():
    c = FakeClient([
        response([text("Let me compute."), tool_use("calculator", {"expression": "0.175*2840"})]),
        response([text("The answer is 497.")]),
    ])
    run = agent.run_agent(TASK, "v1", client=c)
    assert run["status"] == "finished"
    assert run["final_answer"] == "The answer is 497."
    tool_steps = [s for s in run["steps"] if s["type"] == "tool"]
    assert tool_steps[0]["output"] == "497.0" and tool_steps[0]["error"] is False
    assert run["tokens"] == 30
    assert run["model_version"] == "fake-model-001"
    # turn 2 sees: user question, model turn (with the call), user turn with the result
    second = c.calls[1]["contents"]
    assert [x.role for x in second] == ["user", "model", "user"]
    fr = second[-1].parts[0].function_response
    assert fr.name == "calculator" and fr.id == "call_1" and fr.response == {"output": "497.0"}


def test_agent_parallel_calls_returned_in_one_turn():
    c = FakeClient([
        response([tool_use("calculator", {"expression": "1+1"}, "a"),
                  tool_use("calculator", {"expression": "2+2"}, "b")]),
        response([text("done")]),
    ])
    agent.run_agent(TASK, "v1", client=c)
    last = c.calls[1]["contents"][-1]
    assert [p.function_response.id for p in last.parts] == ["a", "b"]


def test_agent_tool_error_does_not_crash():
    c = FakeClient([
        response([tool_use("calculator", {"expression": "1/0"})]),
        response([tool_use("nonexistent", {})]),
        response([text("I could not compute it.")]),
    ])
    run = agent.run_agent(TASK, "v1", client=c)
    errs = [s for s in run["steps"] if s["type"] == "tool"]
    assert all(s["error"] for s in errs)
    assert "ZeroDivisionError" in errs[0]["output"]
    assert "error" in c.calls[1]["contents"][-1].parts[0].function_response.response


def test_agent_step_limit(monkeypatch):
    monkeypatch.setattr(agent, "MAX_STEPS", 3)
    c = FakeClient([response([tool_use("calculator", {"expression": "1+1"})])] * 3)
    run = agent.run_agent(TASK, "v1", client=c)
    assert run["status"] == "step_limit"
    assert len(c.calls) == 3


def test_agent_config_disables_auto_function_calling():
    cfg = agent.make_config(agent.VERSIONS["v2"])
    assert cfg.automatic_function_calling.disable is True
    names = [d.name for d in cfg.tools[0].function_declarations]
    assert names == ["calculator", "web_search", "run_python"]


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
    assert c.calls[0]["config"].response_mime_type == "application/json"


def test_judge_empty_response():
    c = FakeClient([response([], finish="SAFETY")])
    label, ev = classify.label_run(TASK, _run("426", tools=["calculator"]), client=c)
    assert label == "other" and "SAFETY" in ev


def test_judge_parse_errors():
    assert classify.parse_judge("not json")[0] == "other"
    assert classify.parse_judge('{"label": "made_up"}')[0] == "other"
    assert classify.parse_judge('```json\n{"label": "wrong_tool", "evidence": "x"}\n```') == ("wrong_tool", "x")
