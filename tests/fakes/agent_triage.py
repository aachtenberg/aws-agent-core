"""Stand-in for graph/agent_triage.py: run_stream() with the signature and event shapes of the real module."""

DEFAULT_MODEL = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
DEFAULT_REGION = "us-east-1"
DEFAULT_MAX_STEPS = 20
DEFAULT_MAX_TOKENS = 4096

calls = []


def run_stream(prompt, model=DEFAULT_MODEL, region=DEFAULT_REGION, max_steps=DEFAULT_MAX_STEPS,
               ca_bundle=None, max_tokens=DEFAULT_MAX_TOKENS, history=None, evidence=None,
               cancel_event=None):
    call = {"prompt": prompt, "model": model, "region": region, "max_steps": max_steps,
            "ca_bundle": ca_bundle, "max_tokens": max_tokens, "history": history,
            "executed_steps": [], "closed": False}
    calls.append(call)
    if prompt == "raise-early":  # e.g. _maybe_save_last_answer failing before run_stream's try
        raise OSError("read-only file system: out/")
    try:
        yield {"event": "usage", "reason": "start", "model": model}
        if prompt == "boom":  # run_stream catches loop exceptions itself and yields this
            yield {"event": "error", "error": "bedrock exploded", "partial_answer": "", "model": model}
            return
        step = 0
        while True:
            step += 1
            yield {"event": "tool_call", "step": step, "call_index": 1, "call_id": f"{step}-1",
                   "tool": "query_graph", "args": {"cypher": "MATCH (n) RETURN n"}}
            call["executed_steps"].append(step)
            evidence.append({"step": step, "tool": "query_graph", "args": {}, "result": [{"n": step}]})
            yield {"event": "tool_result", "step": step, "call_index": 1, "call_id": f"{step}-1",
                   "tool": "query_graph", "result_preview": "[{\"n\": 1}]"}
            if prompt != "forever" and step == 2:
                break
        yield {"event": "diagram", "mermaid": "```mermaid\ngraph TD; a-->b\n```"}
        yield {"event": "answer", "answer": f"answer to: {prompt}", "model": model}
    finally:
        call["closed"] = True
