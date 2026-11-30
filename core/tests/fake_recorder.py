"""Attrappe für `mcp_servers.input.record` (M4.14): wartet, bis stdin zu ist, und meldet einen
gespeicherten Ablauf. Argumente werden in die Datei aus JARVIS_TEST_ARGS geschrieben."""

import json
import os
import sys

if os.environ.get("JARVIS_TEST_ARGS"):
    with open(os.environ["JARVIS_TEST_ARGS"], "w", encoding="utf-8") as fh:
        fh.write(" ".join(sys.argv[1:]))
sys.stdin.read()
print(json.dumps({"ok": True, "name": "Ablauf Test", "schritte": 3, "nicht_aufgenommen": 1}))
