#!/usr/bin/env python3
"""
AgentCore Runtime entrypoint for the SRE triage agent.

Purpose:
    Host the existing agent_triage.run_stream() generator in Amazon Bedrock AgentCore
    Runtime without changing it. This is a new file next to agent_triage.py; it only
    imports existing modules.

Contract (POST /invocations; the response is text/event-stream, "data: <json>\\n\\n"):
    Request payload:
        {"action": "triage", "prompt": "...",
         "history": [{"role": "user"|"assistant", "text": "...", "evidence": [...]}],
         "model": "<optional, must be allow-listed>", "max_steps": 20, "max_tokens": 4096,
         "tool_max_rows": 200}
        {"action": "cypher", "cypher": "MATCH ...", "params": {...}}
    Events: exactly the dicts run_stream() already yields for the Flask UI
        (tool_call, tool_result, diagram, chart, notebook, document, budget_extended,
        continuation, usage, answer, error, cancelled), plus:
        {"event": "evidence", "evidence": [...]}   after "answer"; the UI tier stores it
                                                    with the turn (save_tool_evidence)
        {"event": "result", "data": ...}           cypher action
        {"event": "error", "error": str, "error_type": str}

Snapshot:
    The graph file and the DuckDB index are either shipped with the code, or fetched from S3
    on the first request (TRIAGE_SNAPSHOT_S3_URI). Either way the DuckDB connection is opened
    here first, with file and network access off (see lock_down_duckdb).

Isolation (the UI tier must guarantee this):
    One AgentCore session per user and chat; never share a runtimeSessionId between users.
    The existing code keeps per-request settings in module globals (app.py sets
    agent_tools.DEFAULT_MAX_ROWS on every request), which is only safe because each
    AgentCore session runs in its own microVM.

Cancellation:
    Closing the stream (caller disconnects) closes run_stream() at its next yield, which
    runs its own finally block. No further Bedrock or tool calls are made.

Environment:
    AWS_REGION               Bedrock region (default: agent_triage.DEFAULT_REGION)
    DYNATRACE_URL            read by agent_tools, unchanged
    DYNATRACE_API_TOKEN_SECRET_ID
                             Secrets Manager secret holding the read-only Dynatrace token.
                             Loaded into DYNATRACE_API_TOKEN at startup, before agent_tools is
                             imported, so agent_tools needs no change. Leave unset to pass
                             DYNATRACE_API_TOKEN directly (local runs).
    TRIAGE_SNAPSHOT_S3_URI   s3://bucket/prefix whose objects mirror the repo layout:
                               <prefix>/graph/<graph file>
                               <prefix>/knowledge-base/duckdb/operational-index.duckdb
                             Use a new prefix per snapshot; never overwrite one in place.
                             Leave unset when the snapshot ships with the code.
    TRIAGE_SNAPSHOT_DIR      where a fetched snapshot is written (default: <tmp>/triage-snapshot).
                             Must not be a directory Python imports from.
    TRIAGE_DUCKDB_EXTERNAL_ACCESS
                             set to 1 only if the index has views over external files
    TRIAGE_ALLOWED_MODELS    comma-separated model IDs callers may pick
                             (default: agent_triage.DEFAULT_MODEL only)
    TRIAGE_MAX_STEPS_CAP     ceiling on the starting round budget callers ask for (default 40)
    TRIAGE_MAX_TOKENS_CAP    ceiling on per-call max_tokens callers ask for (default 8192)
    TRIAGE_TOOL_MAX_ROWS_CAP ceiling on tool_max_rows callers ask for (default 1000)
    TRIAGE_MAX_TOTAL_ROUNDS  hard stop on tool rounds per investigation (default 60);
                             run_stream() renews its budget forever, so this is the only
                             total ceiling in a shared deployment
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
from pathlib import Path

from bedrock_agentcore import BedrockAgentCoreApp

_GRAPH_DIR = Path(__file__).resolve().parent
if str(_GRAPH_DIR) not in sys.path:
    sys.path.insert(0, str(_GRAPH_DIR))

# Environment variable -> variable naming the Secrets Manager secret that fills it.
_SECRET_ENV = {"DYNATRACE_API_TOKEN": "DYNATRACE_API_TOKEN_SECRET_ID"}


def load_secret_env(client=None) -> list[str]:
    """Fill credentials from Secrets Manager into os.environ. Returns the names it set.

    A variable that is already set is left alone. A secret that cannot be read raises:
    starting without the credential would only fail later, on the first tool call.
    """
    loaded = []
    for target, pointer in _SECRET_ENV.items():
        secret_id = os.environ.get(pointer, "").strip()
        if not secret_id or os.environ.get(target):
            continue
        if client is None:
            import boto3

            client = boto3.client("secretsmanager", region_name=os.environ.get("AWS_REGION"))
        os.environ[target] = client.get_secret_value(SecretId=secret_id)["SecretString"].strip()
        loaded.append(target)
    return loaded


load_secret_env()

import agent_tools  # noqa: E402
import agent_triage  # noqa: E402

app = BedrockAgentCoreApp()

_DEFAULT_TOOL_MAX_ROWS = agent_tools.DEFAULT_MAX_ROWS
_REPO_ROOT = _GRAPH_DIR.parent
# agent_tools path constants; query_graph() and query_duckdb() read them at call time.
_SNAPSHOT_PATH_NAMES = ("LADYBUG_DB_PATH", "DUCKDB_PATH")
_prepare_lock = threading.Lock()
_prepared = False


def fetch_snapshot(client=None) -> list[str]:
    """Download the snapshot from S3 and point agent_tools at it. Returns what it downloaded.

    Files go under TRIAGE_SNAPSHOT_DIR, never into the code directory: SQL and Cypher can
    write files (see lock_down_duckdb), so nothing Python imports from may be writable.
    """
    uri = os.environ.get("TRIAGE_SNAPSHOT_S3_URI", "").strip()
    if not uri:
        return []
    bucket, _, prefix = uri.removeprefix("s3://").partition("/")
    prefix = prefix.strip("/") + "/" if prefix.strip("/") else ""
    dest_root = Path(os.environ.get("TRIAGE_SNAPSHOT_DIR")
                     or Path(tempfile.gettempdir()) / "triage-snapshot").resolve()
    if client is None:
        import boto3

        client = boto3.client("s3", region_name=os.environ.get("AWS_REGION"))

    downloaded = []
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            rel = obj["Key"][len(prefix):]
            if not rel or rel.endswith("/"):
                continue
            dest = (dest_root / rel).resolve()
            if dest_root not in dest.parents:
                raise ValueError(f"snapshot key escapes the snapshot directory: {obj['Key']}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            client.download_file(bucket, obj["Key"], str(dest))
            downloaded.append(rel)
    if not downloaded:
        raise RuntimeError(f"no snapshot objects found under {uri}")

    for name in _SNAPSHOT_PATH_NAMES:
        current = getattr(agent_tools, name, None)
        if current is None:
            continue
        try:
            rel_path = Path(current).resolve().relative_to(_REPO_ROOT)
        except ValueError:
            continue
        if (dest_root / rel_path).exists():
            setattr(agent_tools, name, dest_root / rel_path)
    return downloaded


def lock_down_duckdb() -> bool:
    """Open agent_tools' DuckDB connection with file and network access switched off.

    agent_tools opens it read_only=True. That stops changes to the database, but SQL can
    still read and write other files (read_text(), COPY ... TO) and load extensions. The
    model writes that SQL, and what the model reads (tickets, attachments, logs) is
    untrusted. query_duckdb() reuses a connection that is already open, so opening it here
    first is enough. Returns True if this call opened it.
    """
    if os.environ.get("TRIAGE_DUCKDB_EXTERNAL_ACCESS") == "1":
        return False
    path = getattr(agent_tools, "DUCKDB_PATH", None)
    if getattr(agent_tools, "_duckdb_conn", None) is not None or path is None or not Path(path).exists():
        return False  # already open, or missing (query_duckdb reports a missing file itself)
    import duckdb

    agent_tools._duckdb_conn = duckdb.connect(
        str(path), read_only=True,
        config={"enable_external_access": "false", "lock_configuration": "true"})
    return True


def _prepare() -> None:
    """Once per process, before any tool can run. A failure is retried on the next request."""
    global _prepared
    with _prepare_lock:
        if _prepared:
            return
        fetch_snapshot()
        lock_down_duckdb()
        _prepared = True


def _allowed_models() -> list[str]:
    raw = os.environ.get("TRIAGE_ALLOWED_MODELS", "")
    models = [m.strip() for m in raw.split(",") if m.strip()]
    return models or [agent_triage.DEFAULT_MODEL]


def _bounded_int(value, default: int, cap_env: str, cap_default: int) -> int:
    cap = int(os.environ.get(cap_env, cap_default))
    try:
        n = int(value) if value is not None else default
    except (TypeError, ValueError):
        n = default
    return max(1, min(n, cap))


def _clean_history(raw) -> list[dict]:
    if not isinstance(raw, list):
        return []
    history = []
    for item in raw:
        if not isinstance(item, dict) or item.get("role") not in ("user", "assistant"):
            continue
        turn = {"role": item["role"], "text": str(item.get("text") or "")}
        if isinstance(item.get("evidence"), list):
            turn["evidence"] = item["evidence"]
        history.append(turn)
    return history


def _error(message: str, error_type: str) -> dict:
    return {"event": "error", "error": message, "error_type": error_type}


def _triage(payload: dict, session_id: str | None):
    prompt = str(payload.get("prompt") or "").strip()
    if not prompt:
        yield _error("prompt is required", "bad_request")
        return

    model = payload.get("model") or agent_triage.DEFAULT_MODEL
    if model not in _allowed_models():
        yield _error(f"model not allowed: {model}", "bad_request")
        return

    # Same thing web/app.py does per request: tool functions read this at call time.
    agent_tools.DEFAULT_MAX_ROWS = _bounded_int(payload.get("tool_max_rows"), _DEFAULT_TOOL_MAX_ROWS,
                                                "TRIAGE_TOOL_MAX_ROWS_CAP", 1000)
    max_rounds = int(os.environ.get("TRIAGE_MAX_TOTAL_ROUNDS", 60))
    evidence: list = []
    # Marks the session HealthyBusy so AgentCore doesn't treat a long run as idle.
    task_id = app.add_async_task("triage", {"session_id": session_id})
    stream = None
    try:
        _prepare()
        stream = agent_triage.run_stream(
            prompt,
            model=model,
            region=os.environ.get("AWS_REGION", agent_triage.DEFAULT_REGION),
            max_steps=_bounded_int(payload.get("max_steps"), agent_triage.DEFAULT_MAX_STEPS,
                                   "TRIAGE_MAX_STEPS_CAP", 40),
            ca_bundle=None,  # AWS has no TLS-intercepting proxy; use the system trust store
            max_tokens=_bounded_int(payload.get("max_tokens"), agent_triage.DEFAULT_MAX_TOKENS,
                                    "TRIAGE_MAX_TOKENS_CAP", 8192),
            history=_clean_history(payload.get("history")),
            evidence=evidence,
        )
        for evt in stream:
            kind = evt.get("event") if isinstance(evt, dict) else None
            if kind == "tool_call" and int(evt.get("step") or 0) > max_rounds:
                # Returning closes run_stream at this yield, before the tool runs.
                yield _error(f"Stopped after {max_rounds} tool rounds without a final answer "
                             "(TRIAGE_MAX_TOTAL_ROUNDS).", "round_limit")
                return
            yield evt
            if kind == "answer":
                yield {"event": "evidence", "evidence": evidence}
    except Exception as exc:  # noqa: BLE001 - raised outside run_stream's own handler
        yield _error(str(exc), type(exc).__name__)
    finally:
        if stream is not None:
            stream.close()
        app.complete_async_task(task_id)


def _cypher(payload: dict):
    cypher = str(payload.get("cypher") or "").strip()
    if not cypher:
        yield _error("cypher is required", "bad_request")
        return
    try:
        _prepare()
        yield {"event": "result",
               "data": agent_tools.query_graph(cypher, payload.get("params"), with_metadata=True)}
    except Exception as exc:  # noqa: BLE001
        yield _error(str(exc), type(exc).__name__)


@app.entrypoint
def invoke(payload, context):
    payload = payload if isinstance(payload, dict) else {}
    action = payload.get("action", "triage")
    if action == "triage":
        yield from _triage(payload, getattr(context, "session_id", None))
    elif action == "cypher":
        yield from _cypher(payload)
    else:
        yield _error(f"unknown action: {action}", "bad_request")


if __name__ == "__main__":
    app.run()
