"""Create MongoDB collections, validators and indexes.   python scripts/init_db.py"""
import _common  # noqa: F401
from app.database.init_db import init_database
from app.database.client import ping

print("Ping:", ping())
print(init_database())
