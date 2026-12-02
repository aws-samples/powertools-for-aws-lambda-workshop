#!/usr/bin/env bash
# Replace the working files with the tested solution for a lab.
# Usage: ./scripts/apply-solution.sh lab-1|lab-2|lab-3
set -euo pipefail

cd "$(dirname "$0")/.."
LAB="${1:-}"

case "$LAB" in
  lab-1)
    cp solutions/lab-1/observability.py src/observability.py
    cp solutions/lab-1/app.py src/app.py
    ;;
  lab-2)
    cp solutions/lab-2/observability.py src/observability.py
    cp solutions/lab-2/app.py src/app.py
    cp solutions/lab-2/agent.py src/agent.py
    ;;
  lab-3)
    cp solutions/lab-2/agent.py src/agent.py
    cp solutions/lab-3/observability.py src/observability.py
    cp solutions/lab-3/app.py src/app.py
    cp solutions/lab-3/evidence_gate.py src/evidence_gate.py
    ;;
  *)
    echo "Usage: $0 lab-1|lab-2|lab-3" >&2
    exit 2
    ;;
esac

echo "Applied the $LAB solution to src/. Run: sam build && sam deploy"
