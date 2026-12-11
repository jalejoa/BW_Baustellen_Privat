import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
PLANET_API_KEY = os.environ["PLANET_API_KEY"]

BASEMAPS_API_URL = "https://api.planet.com/basemaps/v1"

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = PROJECT_ROOT / "data"
DATA_PLANET = DATA_DIR / "planet"
DATA_QUADS = DATA_PLANET / "quads"
DATA_MOSAICS = DATA_PLANET / "mosaics"
DATA_MODELS = DATA_DIR / "models"

if __name__ == "__main__":
    print("PROJECT_ROOT:", PROJECT_ROOT)
    print("DATA_PLANET:", DATA_PLANET)
    print("DATA_QUADS:", DATA_QUADS)
    print("DATA_MOSAICS:", DATA_MOSAICS)
    print("DATA_MODELS:", DATA_MODELS)
