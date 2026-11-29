"""The agent's three tools: calculator, web_search, run_python.

Tool functions return strings. Problems are raised as exceptions; the agent
loop catches them and sends them back to the model as is_error tool results.
"""
import ast
import json
import math
import operator
import os
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable

from config import SEARCH_CACHE

# ---------------------------------------------------------------- calculator

BIN_OPS: dict[type, Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
}
UNARY_OPS: dict[type, Callable[[Any], Any]] = {ast.USub: operator.neg, ast.UAdd: operator.pos}
FUNCS: dict[str, Callable[..., Any]] = {
    "sqrt": math.sqrt, "log": math.log, "log10": math.log10, "exp": math.exp,
    "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil,
}
CONSTS: dict[str, float] = {"pi": math.pi, "e": math.e}
MAX_EXPONENT = 10_000  # stop 9**9**9 from hanging the process


def _eval(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name) and node.id in CONSTS:
        return CONSTS[node.id]
    if isinstance(node, ast.BinOp) and type(node.op) in BIN_OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > MAX_EXPONENT:
            raise ValueError(f"exponent too large (max {MAX_EXPONENT})")
        return BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in UNARY_OPS:
        return UNARY_OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
            and node.func.id in FUNCS and not node.keywords:
        return FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise ValueError(f"unsupported expression element: {ast.dump(node)[:60]}")


def calculator(expression: str) -> str:
    """Safely evaluate an arithmetic expression (no eval)."""
    result = _eval(ast.parse(expression.strip(), mode="eval").body)
    if isinstance(result, float):
        result = float(f"{result:.12g}")  # hide float noise: 496.99999999999994 -> 497.0
    return str(result)


# ---------------------------------------------------------------- web_search

def _load_cache() -> dict[str, list[dict[str, str]]]:
    if not os.path.exists(SEARCH_CACHE):
        return {}
    with open(SEARCH_CACHE, encoding="utf-8") as f:
        return json.load(f)


def _save_cache(cache: dict[str, list[dict[str, str]]]) -> None:
    os.makedirs(os.path.dirname(SEARCH_CACHE), exist_ok=True)
    with open(SEARCH_CACHE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=1)


def _ddgs_search(query: str, max_results: int, attempts: int = 3) -> list[dict[str, str]]:
    """Search via ddgs. Its backends fail intermittently, so retry before giving up."""
    from ddgs import DDGS  # imported lazily so tests run offline
    last: Exception | None = None
    for i in range(attempts):
        try:
            rs = DDGS().text(query, max_results=max_results) or []
            if rs:
                return [{"title": r.get("title", ""), "snippet": r.get("body", ""),
                         "url": r.get("href", "")} for r in rs]
        except Exception as e:  # noqa: BLE001 - ddgs raises a generic DDGSException
            last = e
        time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"web search failed after {attempts} attempts: {last or 'no results'}")


def web_search(query: str, max_results: int = 3) -> str:
    """Return the top results as JSON. Results are cached by query."""
    key = query.strip()
    cache = _load_cache()
    if key not in cache:
        cache[key] = _ddgs_search(key, max_results)
        _save_cache(cache)
    return json.dumps(cache[key], ensure_ascii=False)


# ---------------------------------------------------------------- run_python

PY_TIMEOUT_S = 10
PY_MAX_OUTPUT = 2000


def run_python(code: str) -> str:
    """Run code in a subprocess in a temp dir. NOT a real sandbox."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "snippet.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        try:
            p = subprocess.run([sys.executable, "-I", path], capture_output=True,
                               text=True, timeout=PY_TIMEOUT_S, cwd=d)
        except subprocess.TimeoutExpired:
            raise TimeoutError(f"code did not finish within {PY_TIMEOUT_S} seconds")
    out = (p.stdout + p.stderr)[:PY_MAX_OUTPUT]
    if p.returncode != 0:
        raise RuntimeError(out or f"exit code {p.returncode}")
    return out if out else "(no output - did you forget to print?)"


TOOLS: dict[str, Callable[..., str]] = {
    "calculator": calculator, "web_search": web_search, "run_python": run_python,
}


def _schema(name: str, desc: str, arg: str, arg_desc: str = "") -> dict[str, Any]:
    prop: dict[str, Any] = {"type": "string"}
    if arg_desc:
        prop["description"] = arg_desc
    return {"name": name, "description": desc,
            "input_schema": {"type": "object", "properties": {arg: prop},
                             "required": [arg]}}


# v1: deliberately minimal descriptions (the baseline).
TOOL_SCHEMAS: list[dict[str, Any]] = [
    _schema("calculator", "Evaluate an arithmetic expression.", "expression"),
    _schema("web_search", "Search the web.", "query"),
    _schema("run_python", "Run Python code and return stdout.", "code"),
]

# v2: say when to use / not use each tool, with example calls and format rules.
TOOL_SCHEMAS_V2: list[dict[str, Any]] = [
    _schema(
        "calculator",
        "Evaluate ONE arithmetic expression exactly. Use for any arithmetic: percentages, "
        "large multiplications, compound interest, unit conversions. Supports + - * / // % ** "
        "and sqrt, log, log10, exp, abs, round, floor, ceil, pi, e. Do NOT use for loops, "
        "counting, primes, or string work (use run_python). "
        'Example: {"expression": "50000 * 1.08 ** 3"}',
        "expression",
        "A plain arithmetic expression: numbers only, no units, no commas, no '%' "
        "signs for percent (write 0.175 * 2840), no variable names.",
    ),
    _schema(
        "web_search",
        "Search the web and get the top 3 results (title, snippet, url) as JSON. Use for "
        "facts you are not certain of: people, dates, places, papers. Do NOT use for math "
        "or for things you can compute. Read the snippets carefully; if they do not contain "
        "the answer, search again with a more specific query. "
        'Example: {"query": "Attention Is All You Need paper first author"}',
        "query",
        "A short keyword query (3-8 words), not a full sentence.",
    ),
    _schema(
        "run_python",
        "Run a standalone Python 3 script and return what it prints. Use for counting, "
        "loops, primes, sequences, digit sums, and string operations. Only the standard "
        "library is available, there is no network, and the script must finish in 10 "
        "seconds. You MUST print() the result. "
        'Example: {"code": "print(sum(int(d) for d in str(2**100)))"}',
        "code",
        "Complete Python source code that prints the answer.",
    ),
]
