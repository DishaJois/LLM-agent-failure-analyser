"""Tool-using agent loop on the Gemini API (google-genai), with manual function calling.

run_agent(task, version) runs one task and returns a run record (see README).
"""
import re
import time
import uuid
from typing import Any

from google import genai
from google.genai import types

from config import AGENT_MODEL, MAX_STEPS, MAX_TOKENS
from llm import finish_reason, get_client, response_text, to_declarations, total_tokens
from tools import TOOL_SCHEMAS, TOOL_SCHEMAS_V2, TOOLS

V1_SYSTEM = "You are a helpful assistant. Use tools when helpful."

V2_SYSTEM = f"""You are a careful assistant that answers questions using tools.

Rules:
1. Never do arithmetic in your head. Use the calculator for any arithmetic, even if it looks easy.
2. Use run_python for counting, loops, primes, sequences, digit sums and string operations. Always print() the result.
3. Use web_search for facts you are not completely certain of. Read the returned snippets before answering; if they do not contain the answer, refine the query.
4. If a simple, stable fact needs no lookup or computation (for example a capital city), answer directly without tools.
5. Before your final answer, quote the tool output the answer is based on.
6. You have a budget of {MAX_STEPS} steps. If a tool keeps failing, change approach; on your last steps give your best answer instead of retrying.
7. Before answering, check that your answer responds to exactly what was asked (units, rounding, which item).
8. End with a line of the form: FINAL ANSWER: <answer>"""

VERSIONS: dict[str, dict[str, Any]] = {
    "v1": {"system": V1_SYSTEM, "schemas": TOOL_SCHEMAS, "validate_args": False},
    "v2": {"system": V2_SYSTEM, "schemas": TOOL_SCHEMAS_V2, "validate_args": True},
}


def validate_args(name: str, args: dict[str, Any]) -> str | None:
    """v2 argument checks. Returns a helpful error message, or None if OK."""
    if name == "calculator":
        expr = str(args.get("expression", ""))
        if re.search(r"%\s*(\*|\)|of\b|$)", expr):  # "17.5% * 2840", "17.5%"
            return "Do not use '%' for percent. Write 17.5% of 2840 as 0.175 * 2840."
        if "," in expr:
            return "Remove thousands separators/commas; write 1234567 not 1,234,567."
        if "=" in expr:
            return "Give only the expression, without '=' or variable assignments."
    if name == "run_python" and "print" not in str(args.get("code", "")):
        return "The code never calls print(), so it would return nothing. Print the result."
    if name == "web_search" and len(str(args.get("query", "")).split()) > 15:
        return "Query is too long. Use 3-8 keywords."
    return None


def call_tool(name: str, args: dict[str, Any], validate: bool) -> tuple[str, bool]:
    """Execute one tool call. Never raises: errors come back as (message, True)."""
    if name not in TOOLS:
        return f"Unknown tool: {name}", True
    if validate:
        problem = validate_args(name, args)
        if problem:
            return "Invalid arguments: " + problem, True
    try:
        return str(TOOLS[name](**args)), False
    except Exception as e:  # noqa: BLE001 - every tool failure goes back to the model
        return f"{type(e).__name__}: {e}", True


def make_config(cfg: dict[str, Any]) -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        system_instruction=cfg["system"],
        tools=[types.Tool(function_declarations=to_declarations(cfg["schemas"]))],
        # We run the tools ourselves so every call can be logged and checked.
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        max_output_tokens=MAX_TOKENS,
    )


def tool_result_part(fc: types.FunctionCall, out: str, err: bool) -> types.Part:
    payload = {"error": out} if err else {"output": out}
    return types.Part(function_response=types.FunctionResponse(
        id=fc.id, name=fc.name, response=payload))


def run_agent(task: dict[str, Any], version: str = "v1",
              client: genai.Client | None = None) -> dict[str, Any]:
    cfg = VERSIONS[version]
    client = client or get_client()
    gen_config = make_config(cfg)
    contents: list[types.Content] = [
        types.Content(role="user", parts=[types.Part.from_text(text=task["question"])])]
    steps: list[dict[str, Any]] = []
    tokens, start = 0, time.time()
    final, status, model_version = "", "step_limit", None

    for i in range(MAX_STEPS):
        resp = client.models.generate_content(
            model=AGENT_MODEL, contents=contents, config=gen_config)
        tokens += total_tokens(resp)
        model_version = resp.model_version or model_version
        calls = resp.function_calls or []
        if not calls:
            final, status = response_text(resp), "finished"
            steps.append({"step": i, "type": "final", "text": final,
                          "stop_reason": finish_reason(resp)})
            break

        # Append the model turn unchanged: it carries thought signatures the
        # next request needs.
        contents.append(resp.candidates[0].content)
        thought = response_text(resp)
        if thought:
            steps.append({"step": i, "type": "thought", "text": thought})
        parts = []
        for fc in calls:
            args = dict(fc.args or {})
            out, err = call_tool(fc.name or "", args, cfg["validate_args"])
            steps.append({"step": i, "type": "tool", "tool": fc.name, "args": args,
                          "output": out[:1500], "error": err})
            parts.append(tool_result_part(fc, out, err))
        # All results of one turn go back together in a single user turn.
        contents.append(types.Content(role="user", parts=parts))

    return {"run_id": str(uuid.uuid4()), "task_id": task["id"], "version": version,
            "status": status, "final_answer": final, "steps": steps, "tokens": tokens,
            "latency_s": round(time.time() - start, 2), "model": AGENT_MODEL,
            "model_version": model_version}
