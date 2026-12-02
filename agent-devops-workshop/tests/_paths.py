"""Test helpers: import the starter modules from src/ and solution modules from solutions/."""

from __future__ import annotations

import importlib
import importlib.util
import os
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
SOLUTIONS = ROOT / "solutions"

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

# Offline defaults so Powertools and the solutions import without AWS.
os.environ.setdefault("POWERTOOLS_METRICS_NAMESPACE", "OPN401/AgentDevOps")
os.environ.setdefault("POWERTOOLS_SERVICE_NAME", "octank-atlas")
os.environ.setdefault("POWERTOOLS_TRACE_DISABLED", "1")
os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")
# Powertools keys buffered logs by the X-Ray trace id. Lambda sets this; tests set it too.
os.environ.setdefault("_X_AMZN_TRACE_ID", "Root=1-6f1a2b3c-000000000000000000000001;Sampled=1")


def load_solution(lab: str, module_name: str) -> ModuleType:
    """Load solutions/<lab>/<module>.py under a unique name so labs do not clash."""

    path = SOLUTIONS / lab / f"{module_name}.py"
    unique_name = f"{lab.replace('-', '_')}_{module_name}"
    spec = importlib.util.spec_from_file_location(unique_name, path)
    assert spec and spec.loader, f"Cannot load {path}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[unique_name] = module
    # Powertools Loggers that share a service name share the underlying logging.Logger
    # (and its buffer configuration). Give each solution module its own, so the starter's
    # plain Logger() and a solution's buffered Logger() never collide inside one test run.
    previous_service = os.environ.get("POWERTOOLS_SERVICE_NAME")
    os.environ["POWERTOOLS_SERVICE_NAME"] = f"octank-atlas-{unique_name}"
    try:
        spec.loader.exec_module(module)
    finally:
        if previous_service is None:
            os.environ.pop("POWERTOOLS_SERVICE_NAME", None)
        else:
            os.environ["POWERTOOLS_SERVICE_NAME"] = previous_service
    return module


def reload_src(module_name: str) -> ModuleType:
    sys.modules.pop(module_name, None)
    return importlib.import_module(module_name)
