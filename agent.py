"""Tool-using agent loop on a local Ollama model, with manual tool calling.

run_agent(task, version) runs one task and returns a run record (see README).
"""
import ast
import json
import re
import time
import uuid
from typing import Any, Callable

import ollama

from config import AGENT_MODEL, MAX_STEPS, MAX_TOKENS, NUM_CTX, SEED, TEMPERATURE
from llm import get_client, to_ollama_tools, total_tokens
from tools import TOOL_SCHEMAS, TOOL_SCHEMAS_V2, TOOLS

V1_SYSTEM = "You are a helpful assistant. Use tools when helpful."

V2_SYSTEM = f"""You are a careful assistant that answers questions using tools.

Rules:
1. Never do arithmetic in your head. Use the calculator for any arithmetic, even if it looks easy.
2. Use run_python for counting, loops, primes, sequences, digit sums and string operations. Always print() the result.
3. Use web_search for any specific fact: a year, a date, a name, a measurement. Do this even if you think you know it, and never estimate a fact by computing (for example by averaging years). Read the returned snippets before answering; if they do not contain the answer, refine the query.
4. If a simple, stable fact needs no lookup or computation (for example a capital city), answer directly without tools.
5. Call tools through the tool-calling interface. Never write a tool call as JSON text in your reply.
6. A percentage must be divided by 100 before multiplying: 17.5% of 2840 is 0.175 * 2840, not 17.5 * 2840. Use ** for powers, never ^.
7. Before your final answer, quote the tool output the answer is based on.
8. You have a budget of {MAX_STEPS} steps. If a tool keeps failing, change approach; on your last steps give your best answer instead of retrying.
9. Before answering, check that your answer responds to exactly what was asked (units, rounding, which item).
10. End with a line of the form: FINAL ANSWER: <answer>"""

# recover_text_calls: False | "start" (reply starts with a JSON call; v2 as it was run)
#                     | "anywhere" (JSON or python-style call anywhere in the reply)
# nudge_unfinished: if the reply says it will call a tool but does not, ask once to call it.
VERSIONS: dict[str, dict[str, Any]] = {
    "v1": {"system": V1_SYSTEM, "schemas": TOOL_SCHEMAS, "validate_args": False,
           "recover_text_calls": False, "nudge_unfinished": False},
    "v2": {"system": V2_SYSTEM, "schemas": TOOL_SCHEMAS_V2, "validate_args": True,
           "recover_text_calls": "start", "nudge_unfinished": False},
    # v3 = v1's short prompt and tool descriptions + guards that only act on errors.
    # Isolates the guards from v2's long prompt (change one thing at a time).
    "v3": {"system": V1_SYSTEM, "schemas": TOOL_SCHEMAS, "validate_args": True,
           "recover_text_calls": "anywhere", "nudge_unfinished": True},
}

ASSIGN_RE = re.compile(r"(?<![=!<>])=(?!=)")
NUM_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?")
PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")


def unconverted_percent(expr: str, question: str) -> str | None:
    """'17.5% of 2840' asked, '17.5 * 2840' computed: the percent was never divided by 100."""
    if "/100" in expr.replace(" ", "") or "/ 100" in expr:
        return None
    numbers = set(NUM_TOKEN_RE.findall(expr))
    for p in PERCENT_RE.findall(question):
        if p in numbers:
            return p
    return None


def validate_args(name: str, args: dict[str, Any], question: str = "") -> str | None:
    """v2 argument checks. Returns a helpful error message, or None if OK."""
    if name == "calculator":
        expr = str(args.get("expression", ""))
        if re.search(r"%\s*(\*|\)|of\b|$)", expr):  # "17.5% * 2840", "17.5%"
            return "Do not use '%' for percent. Write 17.5% of 2840 as 0.175 * 2840."
        if "^" in expr:
            return "Use ** for powers, not ^. Example: 1.05 ** 24"
        if "," in expr:
            return "Remove thousands separators/commas; write 1234567 not 1,234,567."
        if ASSIGN_RE.search(expr):  # a single '=' (not ==, <=, >=, !=)
            return "Give only the expression, without '=' or variable assignments."
        p = unconverted_percent(expr, question)
        if p:
            return (f"The question says {p}% but the expression uses {p} as a plain number. "
                    f"Divide the percentage by 100 first: {p}% = {p}/100.")
    if name == "run_python" and "print" not in str(args.get("code", "")):
        return "The code never calls print(), so it would return nothing. Print the result."
    if name == "web_search" and len(str(args.get("query", "")).split()) > 15:
        return "Query is too long. Use 3-8 keywords."
    return None


TEXT_CALL_NAME_RE = re.compile(r'"name"\s*:\s*"(\w+)"')
JSON_CALL_RE = re.compile(r'\{\s*"name"\s*:\s*"(\w+)"')
PY_CALL_RE = re.compile(r"\b(" + "|".join(TOOLS) + r")\s*\(")
UNFINISHED_RE = re.compile(
    r"\b(I will|I'll|I am going to|I'm going to|let me|I need to)\b[^.\n]{0,60}?\b("
    + "|".join(TOOLS) + r")\b", re.IGNORECASE)
MAIN_ARG = {s["name"]: s["input_schema"]["required"][0] for s in TOOL_SCHEMAS}

TextCall = tuple[str, dict[str, Any] | None]


def _start_json_call(s: str) -> TextCall | None:
    """v2 behavior: only a reply that *starts* with a JSON tool call."""
    s = s.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    if not s.startswith("{"):
        return None
    try:
        obj = json.loads(s[: s.rfind("}") + 1])
        if isinstance(obj, dict) and obj.get("name") in TOOLS:
            return obj["name"], parse_args(obj.get("parameters", obj.get("arguments", {})))
    except json.JSONDecodeError:
        pass
    m = TEXT_CALL_NAME_RE.search(s)
    return (m.group(1), None) if m and m.group(1) in TOOLS else None


def _json_call_anywhere(s: str) -> TextCall | None:
    """The LAST JSON tool call in the reply (models often 'correct' themselves at the end)."""
    matches = [m for m in JSON_CALL_RE.finditer(s) if m.group(1) in TOOLS]
    if not matches:
        return None
    m = matches[-1]
    try:
        obj, _ = json.JSONDecoder().raw_decode(s, m.start())
        raw = obj.get("parameters", obj.get("arguments", {}))
        return m.group(1), parse_args(raw)
    except (json.JSONDecodeError, AttributeError):
        return m.group(1), None


def _python_call_anywhere(s: str) -> TextCall | None:
    """A python-style call such as run_python(code="print(1)") written in the reply."""
    matches = list(PY_CALL_RE.finditer(s))
    if not matches:
        return None
    m = matches[-1]
    name, tail = m.group(1), s[m.start():]
    for end in range(len(tail), 0, -1):  # longest prefix that parses as one call
        if tail[end - 1] != ")":
            continue
        try:
            node = ast.parse(tail[:end], mode="eval").body
        except SyntaxError:
            continue
        if isinstance(node, ast.Call):
            try:
                args = {k.arg: ast.literal_eval(k.value) for k in node.keywords if k.arg}
                if node.args and not args:
                    args = {MAIN_ARG[name]: ast.literal_eval(node.args[0])}
            except ValueError:
                return name, None
            return (name, {k: str(v) for k, v in args.items()}) if args else (name, None)
    return name, None


def text_tool_call(content: str, mode: str = "anywhere") -> TextCall | None:
    """Detect a tool call written as text instead of a real call.

    Returns (name, args), (name, None) if it is malformed, or None if there is none.
    mode "start" = v2 behavior; "anywhere" = JSON or python-style call anywhere.
    """
    s = (content or "").strip()
    if mode == "start":
        return _start_json_call(s)
    return _json_call_anywhere(s) or _python_call_anywhere(s)


def unfinished_tool_intent(content: str) -> str | None:
    """'... I will use the run_python tool.' with no call: returns the tool name."""
    m = UNFINISHED_RE.search(content or "")
    return m.group(2) if m else None


def call_tool(name: str, args: dict[str, Any], validate: bool,
              question: str = "") -> tuple[str, bool]:
    """Execute one tool call. Never raises: errors come back as (message, True)."""
    if name not in TOOLS:
        return f"Unknown tool: {name}", True
    if validate:
        problem = validate_args(name, args, question)
        if problem:
            return "Invalid arguments: " + problem, True
    try:
        return str(TOOLS[name](**args)), False
    except Exception as e:  # noqa: BLE001 - every tool failure goes back to the model
        return f"{type(e).__name__}: {e}", True


OPTIONS: dict[str, Any] = {"num_predict": MAX_TOKENS, "num_ctx": NUM_CTX,
                           "temperature": TEMPERATURE, "seed": SEED}


def parse_args(raw: Any) -> dict[str, Any]:
    """Small models sometimes send arguments as a JSON string; normalize to a dict."""
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        try:
            val = json.loads(raw)
            return val if isinstance(val, dict) else {"_raw": raw}
        except json.JSONDecodeError:
            return {"_raw": raw}
    return {}


def run_text_call(recovered: tuple[str, dict[str, Any] | None], content: str, i: int,
                  cfg: dict[str, Any], task: dict[str, Any], steps: list[dict[str, Any]],
                  messages: list[Any]) -> None:
    """Run a tool call the model wrote as text, and remind it to call tools properly."""
    name, args = recovered
    if args is None:
        out, err = ("Your reply looks like a tool call written as text, but it is not valid "
                    "JSON. Call the tool through the tool-calling interface instead."), True
    else:
        out, err = call_tool(name, args, cfg["validate_args"], task["question"])
    steps.append({"step": i, "type": "tool", "tool": name, "args": args or {"_raw": content},
                  "output": out[:1500], "error": err, "from_text": True})
    note = " (Note: call tools through the tool-calling interface, not as text.)"
    messages.append({"role": "assistant", "content": content})
    messages.append({"role": "tool", "tool_name": name,
                     "content": (("ERROR: " + out) if err else out) + note})


class StepLog(list):
    """The run's step list; also reports each step as it is logged (for the live demo)."""

    def __init__(self, on_step: Callable[[dict[str, Any]], None] | None = None):
        super().__init__()
        self.on_step = on_step

    def append(self, step: dict[str, Any]) -> None:
        super().append(step)
        if self.on_step:
            self.on_step(step)


def run_agent(task: dict[str, Any], version: str = "v1",
              client: ollama.Client | None = None,
              on_step: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    cfg = VERSIONS[version]
    client = client or get_client()
    tools = to_ollama_tools(cfg["schemas"])
    messages: list[Any] = [{"role": "system", "content": cfg["system"]},
                           {"role": "user", "content": task["question"]}]
    steps: list[dict[str, Any]] = StepLog(on_step)
    tokens, start = 0, time.time()
    final, status = "", "step_limit"
    nudged = False

    for i in range(MAX_STEPS):
        resp = client.chat(model=AGENT_MODEL, messages=messages, tools=tools,
                           options=OPTIONS)
        tokens += total_tokens(resp)
        msg = resp.message
        calls = msg.tool_calls or []
        content = (msg.content or "").strip()
        if not calls:
            mode = cfg["recover_text_calls"]
            recovered = text_tool_call(content, mode) if mode else None
            if recovered:  # v2/v3: a tool call written as text gets run (or explained)
                run_text_call(recovered, content, i, cfg, task, steps, messages)
                continue
            intent = unfinished_tool_intent(content) if cfg["nudge_unfinished"] else None
            if intent and not nudged:  # v3: "I will use run_python." and then nothing
                nudged = True
                steps.append({"step": i, "type": "nudge", "tool": intent, "text": content})
                messages.append({"role": "assistant", "content": content})
                messages.append({"role": "user", "content":
                                 f"You said you would use {intent} but did not call it. "
                                 "Call the tool now, or give your final answer."})
                continue
            final, status = content, "finished"
            steps.append({"step": i, "type": "final", "text": final,
                          "stop_reason": resp.done_reason})
            break

        messages.append(msg)  # the assistant turn with its tool calls, unchanged
        if content:
            steps.append({"step": i, "type": "thought", "text": content})
        for tc in calls:
            name = tc.function.name
            args = parse_args(tc.function.arguments)
            out, err = call_tool(name, args, cfg["validate_args"], task["question"])
            steps.append({"step": i, "type": "tool", "tool": name, "args": args,
                          "output": out[:1500], "error": err})
            # Ollama has no is_error flag, so failures are marked in the text.
            messages.append({"role": "tool", "tool_name": name,
                             "content": ("ERROR: " + out) if err else out})

    return {"run_id": str(uuid.uuid4()), "task_id": task["id"], "version": version,
            "status": status, "final_answer": final, "steps": steps, "tokens": tokens,
            "latency_s": round(time.time() - start, 2), "model": AGENT_MODEL}
