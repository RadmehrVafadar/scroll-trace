"""Select and pin the next Scroll 1 panel using the public cube directory coordinates."""

import argparse
import hashlib
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

from scan_data import HASHES, ROOT, SOURCE, SURFACE_TEST, atomic_write
from surface_ridge_benchmark import disjoint, selection

V3 = ROOT / "docs/surface-ridge-inputs.json"
MANIFEST = ROOT / "docs/surface-context-inputs.json"
PANEL_SIZE = 16


def split():
    v3 = json.loads(V3.read_text())
    earlier = {name: hashes for name, hashes in HASHES.items() if name not in SURFACE_TEST}
    training = {**earlier, **v3["hashes"]}
    previous = dict(SURFACE_TEST)
    if len(earlier) != 15 or len(training) != 31 or len(previous) != 20:
        raise ValueError("Unexpected historical splits.")
    if not all(disjoint(a, b) for a, b in combinations([*training, *previous], 2)):
        raise ValueError("The historical cubes overlap.")
    return training, previous


def geography(inventory):
    training, previous = split()
    excluded = sorted([*training, *previous])
    candidates = [a for a in inventory if all(disjoint(a, b) for b in excluded)]
    chosen = selection(candidates, excluded, PANEL_SIZE)
    if not 12 <= len(chosen) <= PANEL_SIZE:
        raise ValueError("The directory does not support the requested independent panel size.")
    return excluded, candidates, chosen


def read_manifest(path=MANIFEST):
    record = json.loads(path.read_text())
    inventory = record["directory_origins"]
    excluded, candidates, chosen = geography(inventory)
    if (record["listing_url"] != SOURCE or sorted(set(inventory)) != inventory
            or record["excluded_origins"] != excluded or record["candidate_origins"] != candidates
            or record["selected_origins"] != chosen or set(record["hashes"]) != set(chosen)):
        raise ValueError("The input manifest disagrees with the geographic selection.")
    return record


def pin_one(item):
    name, kind = item
    filename = f"{name}_{kind}.nrrd"
    for attempt in range(3):
        try:
            with urllib.request.urlopen(f"{SOURCE}{name}/{filename}", timeout=100) as response:
                content = response.read()
            break
        except OSError:
            if attempt == 2:
                raise
    if not content.startswith(b"NRRD"):
        raise ValueError(f"Invalid download for {filename}.")
    atomic_write(ROOT / ".scan-cache" / filename, content)
    return name, kind, hashlib.sha256(content).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection-record", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=MANIFEST)
    args = parser.parse_args()
    with urllib.request.urlopen(SOURCE, timeout=40) as response:
        listing = response.read()
    inventory = sorted(set(re.findall(r'href="([0-9]{5}_[0-9]{5}_[0-9]{5})/"', listing.decode())))
    excluded, candidates, chosen = geography(inventory)
    record = {"listing_url": SOURCE, "listing_sha256": hashlib.sha256(listing).hexdigest(),
              "directory_origins": inventory, "excluded_origins": excluded,
              "candidate_origins": candidates, "selected_origins": chosen}
    atomic_write(args.selection_record, (json.dumps(record, indent=2) + "\n").encode())
    print(f"Selected {len(chosen)} of {len(candidates)} available cubes by location.", flush=True)
    record["hashes"] = {name: {} for name in chosen}
    with ThreadPoolExecutor(6) as pool:
        for name, kind, digest in pool.map(pin_one, ((a, b) for a in chosen for b in ("volume", "mask"))):
            record["hashes"][name][kind] = digest
    atomic_write(args.output, (json.dumps(record, indent=2) + "\n").encode())
    print("Pinned the files without decoding the independent labels.")


if __name__ == "__main__":
    main()
