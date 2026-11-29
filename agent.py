"""Tool-using agent loop on a local Ollama model, with manual tool calling.

run_agent(task, version) runs one task and returns a run record (see README).
"""
import json
import re
import time
import uuid
from typing import Any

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

VERSIONS: dict[str, dict[str, Any]] = {
    "v1": {"system": V1_SYSTEM, "schemas": TOOL_SCHEMAS, "validate_args": False,
           "recover_text_calls": False},
    "v2": {"system": V2_SYSTEM, "schemas": TOOL_SCHEMAS_V2, "validate_args": True,
           "recover_text_calls": True},
}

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
        if "=" in expr:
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


def text_tool_call(content: str) -> tuple[str, dict[str, Any] | None] | None:
    """Detect a reply that is a tool call written as JSON text instead of a real call.

    Returns (name, args), (name, None) if the JSON is malformed, or None if the reply
    is not a text tool call.
    """
    s = content.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    if not s.startswith("{"):
        return None
    try:
        obj = json.loads(s[: s.rfind("}") + 1])
        if isinstance(obj, dict) and obj.get("name") in TOOLS:
            raw = obj.get("parameters", obj.get("arguments", {}))
            return obj["name"], parse_args(raw)
    except json.JSONDecodeError:
        pass
    m = TEXT_CALL_NAME_RE.search(s)
    return (m.group(1), None) if m and m.group(1) in TOOLS else None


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


def run_agent(task: dict[str, Any], version: str = "v1",
              client: ollama.Client | None = None) -> dict[str, Any]:
    cfg = VERSIONS[version]
    client = client or get_client()
    tools = to_ollama_tools(cfg["schemas"])
    messages: list[Any] = [{"role": "system", "content": cfg["system"]},
                           {"role": "user", "content": task["question"]}]
    steps: list[dict[str, Any]] = []
    tokens, start = 0, time.time()
    final, status = "", "step_limit"

    for i in range(MAX_STEPS):
        resp = client.chat(model=AGENT_MODEL, messages=messages, tools=tools,
                           options=OPTIONS)
        tokens += total_tokens(resp)
        msg = resp.message
        calls = msg.tool_calls or []
        content = (msg.content or "").strip()
        if not calls:
            recovered = text_tool_call(content) if cfg["recover_text_calls"] else None
            if recovered:  # v2: a tool call written as text gets run (or explained)
                run_text_call(recovered, content, i, cfg, task, steps, messages)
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
