import agent
import classify
from tests.fakes import FakeClient, call, response

TASK = {"id": "t001", "category": "math", "question": "What is 17.5% of 2840?",
        "expected": "497", "match": "numeric", "expected_tool": "calculator"}


def test_agent_tool_then_answer():
    c = FakeClient([
        response("Let me compute.", [call("calculator", {"expression": "0.175*2840"})]),
        response("The answer is 497."),
    ])
    run = agent.run_agent(TASK, "v1", client=c)
    assert run["status"] == "finished"
    assert run["final_answer"] == "The answer is 497."
    tool_steps = [s for s in run["steps"] if s["type"] == "tool"]
    assert tool_steps[0]["output"] == "497.0" and tool_steps[0]["error"] is False
    assert run["tokens"] == 30
    second = c.calls[1]["messages"]
    roles = [m["role"] if isinstance(m, dict) else m.role for m in second]
    assert roles == ["system", "user", "assistant", "tool"]
    assert second[-1] == {"role": "tool", "tool_name": "calculator", "content": "497.0"}
    assert c.calls[0]["tools"][0]["function"]["name"] == "calculator"
    assert c.calls[0]["options"]["temperature"] == 0


def test_agent_parallel_calls_each_get_a_result():
    c = FakeClient([
        response("", [call("calculator", {"expression": "1+1"}),
                      call("calculator", {"expression": "2+2"})]),
        response("done"),
    ])
    agent.run_agent(TASK, "v1", client=c)
    results = [m for m in c.calls[1]["messages"] if isinstance(m, dict) and m["role"] == "tool"]
    assert [r["content"] for r in results] == ["2", "4"]


def test_agent_tool_error_does_not_crash():
    c = FakeClient([
        response("", [call("calculator", {"expression": "1/0"})]),
        response("", [call("nonexistent", {})]),
        response("", [call("calculator", {"wrong_key": "1"})]),
        response("I could not compute it."),
    ])
    run = agent.run_agent(TASK, "v1", client=c)
    errs = [s for s in run["steps"] if s["type"] == "tool"]
    assert len(errs) == 3 and all(s["error"] for s in errs)
    assert "ZeroDivisionError" in errs[0]["output"]
    assert "TypeError" in errs[2]["output"]  # wrong argument name -> bad_args material
    assert c.calls[1]["messages"][-1]["content"].startswith("ERROR: ")


def test_parse_args_string_json():
    assert agent.parse_args('{"expression": "1+1"}') == {"expression": "1+1"}
    assert agent.parse_args("not json") == {"_raw": "not json"}
    assert agent.parse_args(None) == {}


def test_agent_step_limit(monkeypatch):
    monkeypatch.setattr(agent, "MAX_STEPS", 3)
    c = FakeClient([response("", [call("calculator", {"expression": "1+1"})])] * 3)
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
    c = FakeClient([response('{"label": "bad_args", "evidence": "used 0.15"}')])
    label, ev = classify.label_run(TASK, _run("426", tools=["calculator"]), client=c)
    assert (label, ev) == ("bad_args", "used 0.15")
    assert c.calls[0]["format"]["properties"]["label"]["enum"] == classify.JUDGE_LABELS


def test_judge_empty_response():
    c = FakeClient([response("", done_reason="length")])
    label, ev = classify.label_run(TASK, _run("426", tools=["calculator"]), client=c)
    assert label == "other" and "length" in ev


def test_judge_parse_errors():
    assert classify.parse_judge("not json")[0] == "other"
    assert classify.parse_judge('{"label": "made_up"}')[0] == "other"
    assert classify.parse_judge('```json\n{"label": "wrong_tool", "evidence": "x"}\n```') == ("wrong_tool", "x")


# ---------------- v2 fixes, built from real v1 failures

T019_TEXT = '{"name":"run_python","parameters":{"code":"print(" nevertheless".count("e"))"}}'
VALID_TEXT = '{"name": "run_python", "parameters": {"code": "print(6*7)"}}'


def test_text_tool_call_detection():
    assert agent.text_tool_call(VALID_TEXT) == ("run_python", {"code": "print(6*7)"})
    assert agent.text_tool_call(T019_TEXT) == ("run_python", None)  # malformed JSON
    assert agent.text_tool_call("The answer is 4.") is None
    assert agent.text_tool_call('{"name": "not_a_tool"}') is None


def test_v2_runs_text_tool_call():
    c = FakeClient([response(VALID_TEXT), response("FINAL ANSWER: 42")])
    run = agent.run_agent(TASK, "v2", client=c)
    tool = [s for s in run["steps"] if s["type"] == "tool"][0]
    assert tool["from_text"] and tool["output"].strip() == "42" and not tool["error"]
    assert run["final_answer"] == "FINAL ANSWER: 42"


def test_v1_does_not_recover_text_tool_call():
    run = agent.run_agent(TASK, "v1", client=FakeClient([response(VALID_TEXT)]))
    assert run["final_answer"] == VALID_TEXT


def test_v2_percent_and_power_validation():
    q = "What is 17.5% of 2840?"
    out, err = agent.call_tool("calculator", {"expression": "17.5 * 2840"}, True, q)
    assert err and "17.5/100" in out
    assert agent.call_tool("calculator", {"expression": "0.175 * 2840"}, True, q) == ("497.0", False)
    assert agent.call_tool("calculator", {"expression": "17.5 / 100 * 2840"}, True, q) == ("497.0", False)
    q2 = "What is the final amount on 50000 at 8% compound interest per year for 3 years?"
    assert not agent.call_tool("calculator", {"expression": "50000 * 1.08 ** 3"}, True, q2)[1]
    out, err = agent.call_tool("calculator", {"expression": "10000*(1+0.05/12)^24"}, True, "")
    assert err and "**" in out


def test_classifier_labels_text_tool_call_bad_args():
    label, ev = classify.label_run(TASK, _run(T019_TEXT))
    assert label == "bad_args" and "text" in ev


def test_classifier_reuses_cached_judge_label():
    label = classify.label_run(TASK, _run("426", tools=["calculator"]),
                               client=FakeClient([]), cached=("bad_args", "cached"))
    assert label == ("bad_args", "cached")


# ---------------- v3: wider text-call recovery and the unfinished-intent nudge

MID_JSON = ('Here is the corrected code:\n\n{"name": "run_python", "parameters": '
            '{"code":"print((17 + 23 + 42 + 58 + 91) / 5)"}}')
PY_STYLE = "I will call the tool.\n\nrun_python(code=\"print('nevertheless'.count('e'))\")"
INTENT = "The paper was posted in 2015. To compute that year modulo 7, I will use the run_python tool."


def test_text_call_anywhere():
    assert agent.text_tool_call(MID_JSON) == ("run_python",
                                              {"code": "print((17 + 23 + 42 + 58 + 91) / 5)"})
    assert agent.text_tool_call(PY_STYLE) == ("run_python",
                                              {"code": "print('nevertheless'.count('e'))"})
    assert agent.text_tool_call('calculator("2+2")') == ("calculator", {"expression": "2+2"})
    assert agent.text_tool_call("Spiders have eight legs.") is None


def test_v2_start_mode_unchanged():
    assert agent.text_tool_call(MID_JSON, "start") is None
    assert agent.text_tool_call(VALID_TEXT, "start") == ("run_python", {"code": "print(6*7)"})


def test_unfinished_intent():
    assert agent.unfinished_tool_intent(INTENT) == "run_python"
    assert agent.unfinished_tool_intent("I used the calculator: 497.") is None


def test_v3_runs_mid_reply_call_and_nudges_once():
    c = FakeClient([response(PY_STYLE), response(INTENT), response(INTENT)])
    run = agent.run_agent(TASK, "v3", client=c)
    types_ = [s["type"] for s in run["steps"]]
    assert types_ == ["tool", "nudge", "final"]  # second identical intent is not nudged again
    assert run["steps"][0]["output"].strip() == "4"
    assert "did not call it" in c.calls[2]["messages"][-1]["content"]


def test_v3_uses_v1_prompt():
    assert agent.VERSIONS["v3"]["system"] == agent.VERSIONS["v1"]["system"]
    assert agent.VERSIONS["v3"]["schemas"] is agent.VERSIONS["v1"]["schemas"]


def test_validator_assignment_check_ignores_comparisons():
    # v3 t021: 'i % 3 == 0' was wrongly rejected as an assignment
    assert agent.validate_args("calculator", {"expression": "x = 2 + 2"}) is not None
    for ok in ("i % 3 == 0", "2 <= 3", "2 >= 3", "2 != 3"):
        assert agent.validate_args("calculator", {"expression": ok}) is None


# ---------------- judge j2

def test_parse_judge_keeps_first_mistake():
    out = classify.parse_judge('{"first_mistake": "percent not converted", '
                               '"label": "bad_args", "evidence": "used 17.5"}')
    assert out == ("bad_args", "percent not converted: used 17.5")


def test_trace_text_is_readable():
    t = classify.trace_text([{"step": 0, "type": "tool", "tool": "calculator",
                              "args": {"expression": "1/0"}, "output": "ZeroDivisionError",
                              "error": True},
                             {"step": 1, "type": "final", "text": "no idea"}])
    assert "called calculator" in t and "[ERROR]" in t and "(final): no idea" in t


def test_judge_cache_only_reuses_same_prompt_version(tmp_path, monkeypatch):
    p = tmp_path / "labeled.jsonl"
    p.write_text('{"run_id": "a", "label": "bad_args", "evidence": "x"}\n'
                 '{"run_id": "b", "label": "bad_args", "evidence": "y", "judge_version": "j2"}\n',
                 encoding="utf-8")
    monkeypatch.setattr(classify, "JUDGE_PROMPT_VERSION", "j2")
    assert set(classify.previous_judge_labels(str(p))) == {"b"}  # "a" predates versioning = j1


# ---------------- live demo streaming

def test_on_step_reports_each_step_as_it_is_logged():
    seen = []
    c = FakeClient([response("", [call("calculator", {"expression": "17.5 * 1640"})]),
                    response("The answer is 615.")])
    run = agent.run_agent(TASK, "v3", client=c, on_step=seen.append)
    assert [s["type"] for s in seen] == ["tool", "final"]
    assert seen[0]["error"] and "Invalid arguments" in seen[0]["output"]  # validator fired live
    assert seen == list(run["steps"])
    import json
    assert json.loads(json.dumps(run))["steps"] == seen  # still serializes as a plain list
