import json

import pytest

import tools


# ---------------- calculator

@pytest.mark.parametrize("expr, expected", [
    ("2 + 3 * 4", "14"),
    ("0.175 * 2840", "497.0"),
    ("123456789 * 987654321", "121932631112635269"),
    ("-5 + 2", "-3"),
    ("2 ** 10", "1024"),
    ("17 % 5", "2"),
    ("round(sqrt(2017), 2)", "44.91"),
])
def test_calculator_ok(expr, expected):
    assert tools.calculator(expr) == expected


def test_calculator_division_by_zero():
    with pytest.raises(ZeroDivisionError):
        tools.calculator("1 / 0")


def test_calculator_bad_syntax():
    with pytest.raises(SyntaxError):
        tools.calculator("2 +* 3")


@pytest.mark.parametrize("expr", ["__import__('os').system('echo hi')", "x + 1",
                                  "open('f')", "[1, 2]", "True + 1"])
def test_calculator_rejects_unsafe(expr):
    with pytest.raises(ValueError):
        tools.calculator(expr)


def test_calculator_huge_exponent():
    with pytest.raises(ValueError):
        tools.calculator("9 ** 9 ** 9")


# ---------------- run_python

def test_run_python_ok():
    assert tools.run_python("print(6 * 7)").strip() == "42"


def test_run_python_no_print():
    assert "no output" in tools.run_python("x = 1")


def test_run_python_bad_syntax():
    with pytest.raises(RuntimeError, match="SyntaxError"):
        tools.run_python("def f(:\n  pass")


def test_run_python_exception():
    with pytest.raises(RuntimeError, match="ZeroDivisionError"):
        tools.run_python("print(1/0)")


def test_run_python_infinite_loop_times_out(monkeypatch):
    monkeypatch.setattr(tools, "PY_TIMEOUT_S", 1)
    with pytest.raises(TimeoutError):
        tools.run_python("while True:\n    pass")


def test_run_python_truncates_output():
    out = tools.run_python("print('a' * 10000)")
    assert len(out) == tools.PY_MAX_OUTPUT


# ---------------- web_search (offline, fake backend)

def test_web_search_caches(tmp_path, monkeypatch):
    cache = tmp_path / "cache.json"
    monkeypatch.setattr(tools, "SEARCH_CACHE", str(cache))
    calls = []

    def fake(query, max_results):
        calls.append(query)
        return [{"title": "T", "snippet": "S", "url": "U"}]

    monkeypatch.setattr(tools, "_ddgs_search", fake)
    first = tools.web_search("hello")
    second = tools.web_search("hello ")  # whitespace-normalized cache key
    assert json.loads(first) == [{"title": "T", "snippet": "S", "url": "U"}]
    assert first == second
    assert calls == ["hello"]
    assert "hello" in json.loads(cache.read_text(encoding="utf-8"))


# ---------------- registry / schemas

def test_schemas_match_tools():
    for schemas in (tools.TOOL_SCHEMAS, tools.TOOL_SCHEMAS_V2):
        assert {s["name"] for s in schemas} == set(tools.TOOLS)
        for s in schemas:
            assert s["input_schema"]["required"]
