"""Run: python check_ai.py  -> verifies the AI connection."""
from backend.ai_engine import check_connection

r = check_connection()
print(("OK  " if r.ok else "FAIL"), r.message)
raise SystemExit(0 if r.ok else 1)
