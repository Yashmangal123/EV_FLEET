"""Project-relative inputs and strict, atomic JSON output."""
import io
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
FIGURES = ROOT / "figures"
EV_FILE = ROOT / "ev_charging_dataset.csv"
LOCATION_FILE = ROOT / "location_dataset.csv"


def read_ev(path=EV_FILE):
    """Accept a clean CSV or the ZIP's two verified, identical conflict branches."""
    path = Path(path)
    with path.open("rb") as source:
        if not source.readline().startswith(b"<<<<<<< "):
            return pd.read_csv(path)
        branches = source.read().splitlines()
    if not branches or branches.count(b"=======") != 1 or not branches[-1].startswith(b">>>>>>> "):
        raise ValueError(f"Malformed CSV merge markers in {path}")
    split = branches.index(b"=======")
    if not split or branches[:split] != branches[split + 1:-1]:
        raise ValueError(f"Conflicting CSV branches differ in {path}")
    return pd.read_csv(io.BytesIO(b"\n".join(branches[:split])))


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as target:
        temporary = Path(target.name)
        try:
            json.dump(data, target, indent=2, allow_nan=False)
            target.write("\n")
            target.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def read_result(name):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))
