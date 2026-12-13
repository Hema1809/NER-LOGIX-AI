"""Create backend/.env from .env.example with freshly generated random secrets. Never overwrites an existing .env.
Usage:  python scripts/generate_env.py"""
import secrets
from pathlib import Path

backend = Path(__file__).resolve().parents[1]
target, example = backend / ".env", backend / ".env.example"
if target.exists():
    print(f"{target} already exists - not touching it.")
    raise SystemExit(0)
setup_token = secrets.token_urlsafe(18)
out = []
for ln in example.read_text(encoding="utf-8").splitlines():
    if ln.strip() == "JWT_SECRET=":
        ln = f"JWT_SECRET={secrets.token_urlsafe(48)}"
    elif ln.strip() == "SETUP_TOKEN=":
        ln = f"SETUP_TOKEN={setup_token}"
    out.append(ln)
target.write_text("\n".join(out) + "\n", encoding="utf-8")
print(f"Created {target}")
print(f"Your one-time SETUP_TOKEN (type it on the first-run admin screen): {setup_token}")
print("Keep .env private. It is git-ignored and must never be shared or committed.")
