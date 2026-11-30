
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]

CRATE_URL = os.getenv(
    "CRATE_URL",
    "http://localhost:4200"
).rstrip("/")

CRATE_SQL_URL = f"{CRATE_URL}/_sql"

CRATE_TABLE = "mttransito.ettrafficflowobserved"

ORION_URL = os.getenv(
    "ORION_URL",
    "http://localhost:1026"
).rstrip("/")

FIWARE_TENANT = os.getenv(
    "FIWARE_TENANT",
    "transito"
)

GEODATA_DIR = BASE_DIR / "geodata" / "output"

GRAPH_PATH = GEODATA_DIR / "natal.graphml"

SEGMENTS_PATH = GEODATA_DIR / "road_segments.json"

REQUEST_TIMEOUT = 30
