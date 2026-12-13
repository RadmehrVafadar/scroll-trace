"""Pin all unused Scroll 1 cubes from the v4 directory inventory."""

import argparse
import hashlib
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

from scan_data import ROOT, SOURCE, atomic_write
from surface_context_panel import MANIFEST as V4_INPUTS
from surface_context_panel import read_manifest as read_v4
from surface_context_panel import split as v4_split
from surface_ridge_benchmark import disjoint, file_digest

INPUTS = ROOT / "docs/surface-spatial-inputs.json"


def historical():
    training, previous = v4_split()
    former = read_v4()["hashes"]
    history = (*training, *previous, *former)
    if len(set(history)) != 67 or not all(disjoint(a, b) for a, b in combinations(history, 2)):
        raise ValueError("Expected the 67 disjoint historical cubes.")
    return training, previous, former


def geography():
    v4 = read_v4()
    excluded = sorted(name for group in historical() for name in group)
    eligible = [name for name in v4["directory_origins"] if all(disjoint(name, old) for old in excluded)]
    if len(eligible) != 13 or not all(disjoint(a, b) for a, b in combinations(eligible, 2)):
        raise ValueError("The unused v4 inventory does not contain the expected 13 disjoint cubes.")
    return {"catalog": SOURCE, "v4_inventory_sha256": file_digest(V4_INPUTS),
            "excluded_origins": excluded, "selected_origins": eligible}


def read_manifest(path=INPUTS):
    record = json.loads(path.read_text())
    if any(record[key] != value for key, value in geography().items()):
        raise ValueError("The independent geographic panel changed.")
    if set(record["hashes"]) != set(record["selected_origins"]):
        raise ValueError("The panel needs checksums for every selected cube.")
    return record


def pin(item, sealed):
    name, kind = item
    filename = f"{name}_{kind}.nrrd"
    for attempt in range(3):
        try:
            with urllib.request.urlopen(f"{SOURCE}{name}/{filename}", timeout=90) as response:
                data = response.read()
            break
        except OSError:
            if attempt == 2:
                raise
    if not data.startswith(b"NRRD"):
        raise ValueError(f"Invalid response for {filename}.")
    atomic_write(sealed / filename, data)
    return name, kind, hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sealed", type=Path, help="Dedicated directory for unopened fresh input bytes")
    args = parser.parse_args()
    record = geography()
    atomic_write(args.sealed.parent / "fresh-geography.json", (json.dumps(record, indent=2) + "\n").encode())
    print("Frozen coordinates:", " ".join(record["selected_origins"]), flush=True)
    record["hashes"] = {name: {} for name in record["selected_origins"]}
    jobs = [(name, kind) for name in record["selected_origins"] for kind in ("volume", "mask")]
    with ThreadPoolExecutor(6) as pool:
        for name, kind, digest in pool.map(lambda item: pin(item, args.sealed), jobs):
            record["hashes"][name][kind] = digest
    atomic_write(INPUTS, (json.dumps(record, indent=2) + "\n").encode())
    print(f"Pinned {len(jobs)} files without decoding either volume type.")


if __name__ == "__main__":
    main()
