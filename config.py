"""Shared configuration for the England Schools Finder pipeline."""

from pathlib import Path

# ── Paths ──────────────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"

ALL_SCHOOLS_FILE = DATA_DIR / "all_schools.json"
ENGLAND_SCHOOLS_FILE = DATA_DIR / "england_schools.json"
ENGLAND_GEOCODED_FILE = DATA_DIR / "england_schools_geocoded.json"
LONDON_SCHOOLS_FILE = DATA_DIR / "london_schools.json"
GEOCODED_FILE = DATA_DIR / "london_schools_geocoded.json"

# Ensure output dir exists
DATA_DIR.mkdir(exist_ok=True)

# ── Location filters ──────────────────────────────────────────────────────────
LONDON_LOCATIONS = {"London", "Harrow", "Barking", "Upminster"}

WALES_LOCATIONS = {
    "Aberystwyth", "Carmarthen", "Colwyn Bay", "Cowbridge",
    "Crymych", "Pontyclun", "Swansea",
}

# ── Geocoding ──────────────────────────────────────────────────────────────────
NOMINATIM_USER_AGENT = "london-schools-finder/1.0"
GEOCODE_DELAY_SECONDS = 1.1  # Nominatim usage policy

# ── Ofsted ratings ────────────────────────────────────────────────────────────
OFSTED_LABELS = {
    "1": "Outstanding",
    "2": "Good",
    "3": "Requires Improvement",
    "4": "Inadequate",
}
