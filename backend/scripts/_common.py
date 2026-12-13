"""Shared bootstrap for scripts: put backend/ on sys.path and configure logging."""
import logging
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
RAW = BACKEND.parent / "data" / "raw"
PROCESSED = BACKEND.parent / "data" / "processed"
for d in (RAW, PROCESSED, BACKEND.parent / "data" / "boundaries", BACKEND.parent / "data" / "models", BACKEND.parent / "data" / "cache"):
    d.mkdir(parents=True, exist_ok=True)

NE_BBOXES = {  # coarse state boxes (south, west, north, east) used only to tile downloads
    "Assam": (24.1, 89.7, 28.2, 96.1), "Arunachal Pradesh": (26.6, 91.5, 29.5, 97.5), "Manipur": (23.8, 92.9, 25.7, 94.8),
    "Meghalaya": (25.0, 89.8, 26.2, 92.9), "Mizoram": (21.9, 92.2, 24.6, 93.5), "Nagaland": (25.1, 93.3, 27.1, 95.3),
    "Sikkim": (27.0, 88.0, 28.2, 88.95), "Tripura": (22.9, 91.1, 24.6, 92.4),
}
