"""Entry point for AgentCore direct code deployment (zip), which expects main.py at the zip root."""

import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parent / "graph" / "agentcore_entrypoint.py"), run_name="__main__")
