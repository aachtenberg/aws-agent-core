import json

import pytest
from starlette.testclient import TestClient

import agent_tools
import agent_triage
import agentcore_entrypoint as ep

SESSION_HEADER = {"X-Amzn-Bedrock-AgentCore-Runtime-Session-Id": "test-session-0000000000000000000001"}


def sse_events(resp):
    return [json.loads(line[len("data: "):]) for line in resp.text.splitlines() if line.startswith("data: ")]


def post(client, payload):
    return sse_events(client.post("/invocations", json=payload, headers=SESSION_HEADER))


@pytest.fixture
def client():
    agent_triage.calls.clear()
    return TestClient(ep.app)


def test_ping(client):
    assert client.get("/ping").status_code == 200


def test_triage_passes_run_stream_events_through_then_evidence(client):
    resp = client.post("/invocations", json={"prompt": "what runs on host X?"}, headers=SESSION_HEADER)
    assert resp.headers["content-type"].startswith("text/event-stream")
    events = sse_events(resp)
    assert [e["event"] for e in events] == [
        "usage", "tool_call", "tool_result", "tool_call", "tool_result", "diagram", "answer", "evidence"]
    assert events[-2]["answer"] == "answer to: what runs on host X?"
    assert [e["step"] for e in events[-1]["evidence"]] == [1, 2]
    call = agent_triage.calls[-1]
    assert call["ca_bundle"] is None
    assert call["closed"] is True


def test_history_is_cleaned_and_passed(client):
    history = [{"role": "user", "text": "q1"},
               {"role": "assistant", "text": "a1", "evidence": [{"step": 1}]},
               {"role": "system", "text": "ignore me"}, "junk"]
    post(client, {"prompt": "q2", "history": history})
    assert agent_triage.calls[-1]["history"] == [
        {"role": "user", "text": "q1"},
        {"role": "assistant", "text": "a1", "evidence": [{"step": 1}]},
    ]


def test_limits_are_clamped(client, monkeypatch):
    monkeypatch.setenv("TRIAGE_MAX_STEPS_CAP", "30")
    post(client, {"prompt": "q", "max_steps": 500, "max_tokens": "x"})
    call = agent_triage.calls[-1]
    assert call["max_steps"] == 30
    assert call["max_tokens"] == agent_triage.DEFAULT_MAX_TOKENS


def test_tool_max_rows_is_applied_clamped_and_reset(client, monkeypatch):
    monkeypatch.setenv("TRIAGE_TOOL_MAX_ROWS_CAP", "300")
    post(client, {"prompt": "q", "tool_max_rows": 50})
    assert agent_tools.DEFAULT_MAX_ROWS == 50
    post(client, {"prompt": "q", "tool_max_rows": 99999})
    assert agent_tools.DEFAULT_MAX_ROWS == 300
    post(client, {"prompt": "q"})  # not sent: back to the module's own default, not the last caller's value
    assert agent_tools.DEFAULT_MAX_ROWS == 200


def test_model_allow_list(client, monkeypatch):
    assert post(client, {"prompt": "q", "model": "some.other-model"}) == [
        {"event": "error", "error": "model not allowed: some.other-model", "error_type": "bad_request"}]
    assert agent_triage.calls == []

    monkeypatch.setenv("TRIAGE_ALLOWED_MODELS", f"{agent_triage.DEFAULT_MODEL}, some.other-model")
    assert post(client, {"prompt": "q", "model": "some.other-model"})[-2]["event"] == "answer"
    assert agent_triage.calls[-1]["model"] == "some.other-model"


def test_round_limit_stops_before_the_tool_runs(client, monkeypatch):
    monkeypatch.setenv("TRIAGE_MAX_TOTAL_ROUNDS", "3")
    events = post(client, {"prompt": "forever"})
    assert events[-1]["error_type"] == "round_limit"
    call = agent_triage.calls[-1]
    assert call["executed_steps"] == [1, 2, 3]
    assert call["closed"] is True


def test_bad_requests(client):
    assert post(client, {"prompt": "  "})[0]["error_type"] == "bad_request"
    assert post(client, {"action": "drop_tables"})[0]["error"] == "unknown action: drop_tables"


def test_run_stream_error_event_is_passed_through(client):
    events = post(client, {"prompt": "boom"})
    assert events[-1] == {"event": "error", "error": "bedrock exploded", "partial_answer": "",
                          "model": agent_triage.DEFAULT_MODEL}


def test_exception_outside_run_stream_becomes_error_event(client):
    assert post(client, {"prompt": "raise-early"}) == [
        {"event": "error", "error": "read-only file system: out/", "error_type": "OSError"}]


def test_cypher_action(client):
    assert post(client, {"action": "cypher", "cypher": "MATCH (n) RETURN n", "params": {"a": 1}}) == [
        {"event": "result", "data": {"rows": [{"n": 1}], "meta": {"truncated": False}, "params": {"a": 1}}}]
    events = post(client, {"action": "cypher", "cypher": "BAD"})
    assert events[0]["event"] == "error" and events[0]["error_type"] == "ValueError"


def test_disconnect_closes_run_stream_and_clears_busy():
    agent_triage.calls.clear()
    gen = ep.invoke({"prompt": "forever"}, context=None)
    assert next(gen)["event"] == "usage"
    assert next(gen)["event"] == "tool_call"
    assert ep.app.get_current_ping_status().value == "HealthyBusy"
    gen.close()  # what happens when the caller disconnects
    call = agent_triage.calls[-1]
    assert call["closed"] is True
    assert call["executed_steps"] == []  # the tool announced by tool_call never ran
    assert ep.app.get_current_ping_status().value == "Healthy"


class FakeSecrets:
    def __init__(self):
        self.asked = []

    def get_secret_value(self, SecretId):
        self.asked.append(SecretId)
        return {"SecretString": "dt0s16.EXAMPLE\n"}


def test_secret_is_loaded_into_env(monkeypatch):
    monkeypatch.delenv("DYNATRACE_API_TOKEN", raising=False)
    monkeypatch.setenv("DYNATRACE_API_TOKEN_SECRET_ID", "lantern/dynatrace-read-token")
    secrets = FakeSecrets()
    assert ep.load_secret_env(secrets) == ["DYNATRACE_API_TOKEN"]
    assert secrets.asked == ["lantern/dynatrace-read-token"]
    import os
    assert os.environ["DYNATRACE_API_TOKEN"] == "dt0s16.EXAMPLE"


def test_secret_loader_leaves_existing_value_and_skips_when_unconfigured(monkeypatch):
    secrets = FakeSecrets()
    monkeypatch.delenv("DYNATRACE_API_TOKEN_SECRET_ID", raising=False)
    assert ep.load_secret_env(secrets) == []
    monkeypatch.setenv("DYNATRACE_API_TOKEN_SECRET_ID", "lantern/dynatrace-read-token")
    monkeypatch.setenv("DYNATRACE_API_TOKEN", "already-set")
    assert ep.load_secret_env(secrets) == []
    assert secrets.asked == []


class FakeS3:
    def __init__(self, keys):
        self.keys = keys
        self.downloads = []

    def get_paginator(self, name):
        assert name == "list_objects_v2"
        return self

    def paginate(self, Bucket, Prefix):
        keys = [k for k in self.keys if k.startswith(Prefix)]
        return [{"Contents": [{"Key": k} for k in keys[:1]]}, {"Contents": [{"Key": k} for k in keys[1:]]}]

    def download_file(self, bucket, key, dest):
        self.downloads.append((bucket, key))
        with open(dest, "w") as fh:
            fh.write(key)


@pytest.fixture
def snapshot_env(tmp_path, monkeypatch):
    monkeypatch.setenv("TRIAGE_SNAPSHOT_S3_URI", "s3://snapshots/lantern/2026-12-01/")
    monkeypatch.setenv("TRIAGE_SNAPSHOT_DIR", str(tmp_path))
    for name in ("LADYBUG_DB_PATH", "DUCKDB_PATH", "_duckdb_conn"):
        monkeypatch.setattr(agent_tools, name, getattr(agent_tools, name))  # restored after the test
    return tmp_path


def test_snapshot_is_fetched_outside_the_code_dir_and_paths_follow(snapshot_env):
    s3 = FakeS3(["lantern/2026-12-01/graph/contoso_service_graph",
                 "lantern/2026-12-01/knowledge-base/duckdb/operational-index.duckdb",
                 "lantern/2026-12-01/knowledge-base/",          # folder marker, skipped
                 "lantern/2026-11-01/graph/contoso_service_graph"])  # other snapshot, not listed
    assert ep.fetch_snapshot(s3) == ["graph/contoso_service_graph",
                                     "knowledge-base/duckdb/operational-index.duckdb"]
    assert {b for b, _ in s3.downloads} == {"snapshots"}
    assert agent_tools.LADYBUG_DB_PATH == snapshot_env / "graph" / "contoso_service_graph"
    assert agent_tools.DUCKDB_PATH == snapshot_env / "knowledge-base" / "duckdb" / "operational-index.duckdb"
    assert agent_tools.LADYBUG_DB_PATH.read_text() == "lantern/2026-12-01/graph/contoso_service_graph"


def test_snapshot_key_cannot_escape_the_snapshot_dir(snapshot_env):
    with pytest.raises(ValueError, match="escapes"):
        ep.fetch_snapshot(FakeS3(["lantern/2026-12-01/../../graph/agent_tools.py"]))
    assert not (snapshot_env.parent.parent / "graph").exists()


def test_empty_snapshot_prefix_is_an_error(snapshot_env):
    with pytest.raises(RuntimeError, match="no snapshot objects"):
        ep.fetch_snapshot(FakeS3([]))


def test_no_snapshot_uri_means_no_fetch(monkeypatch):
    monkeypatch.delenv("TRIAGE_SNAPSHOT_S3_URI", raising=False)
    s3 = FakeS3(["graph/contoso_service_graph"])
    assert ep.fetch_snapshot(s3) == []
    assert s3.downloads == []


def test_duckdb_is_opened_without_file_or_network_access(tmp_path, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    db = tmp_path / "operational-index.duckdb"
    conn = duckdb.connect(str(db))
    conn.execute("create table services as select 'BILLPAY' as short_name")
    conn.close()
    secret = tmp_path / "secret.txt"
    secret.write_text("dt0s16.EXAMPLE")
    monkeypatch.setattr(agent_tools, "DUCKDB_PATH", db)
    monkeypatch.setattr(agent_tools, "_duckdb_conn", None)

    monkeypatch.setenv("TRIAGE_DUCKDB_EXTERNAL_ACCESS", "1")
    assert ep.lock_down_duckdb() is False and agent_tools._duckdb_conn is None
    monkeypatch.delenv("TRIAGE_DUCKDB_EXTERNAL_ACCESS")

    assert ep.lock_down_duckdb() is True
    conn = agent_tools._duckdb_conn
    assert conn.execute("select short_name from services").fetchall() == [("BILLPAY",)]
    for sql in (f"select content from read_text('{secret}')",
                f"copy (select * from services) to '{tmp_path / 'leak.csv'}'",
                "insert into services values ('x')",
                "set enable_external_access = true"):
        with pytest.raises(duckdb.Error):
            conn.execute(sql)
    assert not (tmp_path / "leak.csv").exists()
    assert ep.lock_down_duckdb() is False  # already open: left alone
    conn.close()


def test_first_request_prepares_once_and_a_failure_is_retried(client, monkeypatch):
    attempts = []

    def flaky_fetch():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("no snapshot objects found under s3://snapshots/x")
        return []

    monkeypatch.setattr(ep, "fetch_snapshot", flaky_fetch)
    monkeypatch.setattr(ep, "_prepared", False)
    first = post(client, {"prompt": "hi"})
    assert [e["event"] for e in first] == ["error"] and "no snapshot objects" in first[0]["error"]
    assert agent_triage.calls == []                       # the agent never started
    assert client.get("/ping").json()["status"] == "Healthy"
    assert post(client, {"prompt": "hi"})[-2]["event"] == "answer"
    assert post(client, {"action": "cypher", "cypher": "MATCH (n) RETURN n"})[0]["event"] == "result"
    assert len(attempts) == 2
