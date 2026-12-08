"""Stand-in for graph/agent_tools.py: the names agentcore_entrypoint.py touches."""

from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
LADYBUG_DB_PATH = _PROJECT_ROOT / "graph" / "contoso_service_graph"
DUCKDB_PATH = _PROJECT_ROOT / "knowledge-base" / "duckdb" / "operational-index.duckdb"
DEFAULT_MAX_ROWS = 200
_duckdb_conn = None


def query_graph(cypher, params=None, with_metadata=False):
    if "BAD" in cypher:
        raise ValueError("parse error")
    return {"rows": [{"n": 1}], "meta": {"truncated": False}, "params": params}
