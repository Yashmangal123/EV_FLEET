"""Check the project's delivery artifacts and documentation links."""
import ast
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from PIL import Image
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "sample_results"
HASHES = {
    "ev_charging_dataset.csv": "b105e7a64a8bf6e4a411ac64e0fd9020e8be4a3b9cad1d3ea7eb49b9ed0c82ad",
    "location_dataset.csv": "9c85962464c14e9f88e42af7883654b1f1241f30e2da09658ea2994c5d777af3",
    "Project Information.pdf": "10026d19afffc5ab169f2b5d32636e592a6f1f3962166b8439cbcf62a4818a38",
    "Optimization_Project.pptx": "7758c907533a57054ab632c14a23310eb29fbf8a78464f7175045c6592d0db52",
}
FIGURE_NAMES = {"algorithm_comparison", "decision_breakdown", "forecast_comparison", "grid_sensitivity",
                "network_map", "pareto_curve", "price_of_realism", "runtime_vs_k", "station_load_vs_grid"}


def invalid_constant(value):
    raise ValueError(f"Invalid JSON constant {value}")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=invalid_constant)


def main():
    counts = Counter()
    for path in [*ROOT.glob("*.py"), *(ROOT / "tests").glob("*.py")]:
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        counts["Python sources parsed"] += 1
    for directory in (ROOT / "results", ARCHIVE):
        for path in directory.rglob("*.json"):
            data = load(path)
            if path.name == "execution.json" and "diagnostics" not in path.parts:
                assert data["exit_status"] == 0, path
                assert (path.parent / data["stdout"]).is_file(), path
                assert (path.parent / data["stderr"]).is_file(), path
            counts["Strict JSON artifacts"] += 1
    for path in ARCHIVE.rglob("*.csv"):
        with path.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.reader(stream))
        assert len(rows) > 1 and len(set(rows[0])) == len(rows[0]), path
        assert all(len(row) == len(rows[0]) for row in rows[1:]), path
        counts["Structured CSV artifacts"] += 1
    for directory in (ROOT / "figures", ARCHIVE / "plots"):
        images = sorted(directory.glob("*.png"))
        assert {p.stem for p in images} == FIGURE_NAMES, directory
        for path in images:
            with Image.open(path) as im:
                im.verify()
            with Image.open(path) as im:
                minimum, maximum = im.convert("L").getextrema()
                assert min(im.size) >= 400 and maximum - minimum >= 50, path
            counts["Decoded, nonblank PNGs"] += 1
    pptx = ROOT / "EV_Fleet_Optimization_Final.pptx"
    with ZipFile(pptx) as archive:
        assert archive.testzip() is None
    deck = Presentation(pptx)
    assert len(deck.slides) == 11 and all(s.shapes.title.text for s in deck.slides)
    counts["PowerPoint slides"] = len(deck.slides)
    for name, original in HASHES.items():
        with (ROOT / name).open("rb") as source:
            fingerprint = hashlib.file_digest(source, "sha256").hexdigest()
        assert fingerprint == original, name
        counts["Original input and proposal checksums matched"] += 1
    documents = [*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md"), ARCHIVE / "SAMPLE_RESULTS.md"]
    for path in documents:
        source = path.read_text(encoding="utf-8")
        assert not re.search(r"^(?:<{7}|={7}|>{7})(?: |$)", source, re.MULTILINE), path
        assert "[RESULT:" not in source, path
        for href in re.findall(r"\]\(([^ )]+)\)", source):
            target = urlsplit(href)
            if not target.scheme:
                resolved = path.parent / unquote(target.path)
                assert resolved.exists(), f"{path}: {href}"
                counts["Valid Markdown local links"] += 1
    for label, count in counts.items():
        print(f"PASS {label}: {count}")


if __name__ == "__main__":
    main()
