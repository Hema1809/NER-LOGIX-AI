"""Load / clear the clearly-labelled SIMULATION dataset.   python scripts/load_demo.py [--clear]"""
import sys
import _common
from app.repositories import repo
from app.services import demo

admin = repo("users").find_one({"role": "admin"})
if not admin:
    raise SystemExit("Create the administrator first (open the web app -> first-run setup).")
print(demo.clear_demo(admin) if "--clear" in sys.argv else demo.load_demo(admin))
