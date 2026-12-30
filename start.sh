#!/bin/bash
# Resume Agent launcher.
# Clears the stray PYTHONPATH so this machine's mixed 3.9/3.14 python environment
# can't interfere, builds the index if it's missing, then serves the local UI.
cd "$(dirname "$0")" || exit 1

if [ ! -f index/chunks.json ]; then
  echo "[start] index missing, building it first..."
  env -u PYTHONPATH python3 ingest.py || exit 1
fi

PORT="${RESUME_AGENT_PORT:-8090}"
echo "[start] Resume Agent running at http://127.0.0.1:${PORT}"
echo "[start] press Ctrl+C to stop"
exec env -u PYTHONPATH python3 server.py