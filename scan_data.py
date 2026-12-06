"""Verified Vesuvius Challenge CT volumes and manual instance labels."""

import gzip
import hashlib
import os
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CUBE = "01744_02256_04048"
SIZE = 256
SOURCE = (
    "https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/"
    "volumetric-instance-labels/instance-labels-harmonized/"
)
HASHES = {
    CUBE: {
        "volume": "3041f5bd3bf5b9d3d68be6a65934c39664d04c2f221ca23561bde0d1376ee110",
        "mask": "5925bff9b6bd5398504bc2aa67621a0632fcadf3d4b2638055e1d4dd7b781e64",
    },
    "07376_03024_04048": {
        "volume": "506b7376cc1e8db240a460ec704dcac06d79ac2a043d92444984633783cfd6dc",
        "mask": "9eb0b7482a473db43992723d2e87e99d9bfde1551682a1756cdf4c2d85f769c2",
    },
    "10192_03792_03792": {
        "volume": "70b67707d5af8fa34577631692baa693812c62397616867781f6c8f4bdc63d2c",
        "mask": "611668636b2c7bb272d11c5f261279d4e1f5b82c229fa4df9be1bb06e4b4b9e8",
    },
    "00064_02664_04304": {
        "volume": "d79abf2aa30a2a51a099c4e9787bc2c5de083ba8d09e38da98f9f6f40e859a0f",
        "mask": "8377d185839da8fb3b7758118d6807556e9fe8de993ef9b85a61438150027c28",
    },
    "08400_04304_03280": {
        "volume": "d2fe39d99bc886618e49eb24c46374732b4e5c59f47adab6803542ccc7e7ebcc",
        "mask": "5228ab264ad7af435ed760ed744b0bae0a19f95ccc008c9aded47c02747d28b4",
    },
}


def cube_bytes(cache: Path, kind: str, offline: bool, cube: str = CUBE) -> bytes:
    name = f"{cube}_{kind}.nrrd"
    path = cache / name
    if path.exists():
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() == HASHES[cube][kind]:
            return raw
        raise ValueError(
            f"Checksum mismatch in {path}. Remove that cache file and rebuild."
        )
    if offline:
        raise FileNotFoundError(
            f"Missing {path}. Run once without --offline to fetch it."
        )

    print(f"Downloading {name} from the Vesuvius Challenge...", flush=True)
    with urllib.request.urlopen(f"{SOURCE}{cube}/{name}", timeout=90) as response:
        raw = response.read()
    if hashlib.sha256(raw).hexdigest() != HASHES[cube][kind]:
        raise ValueError(f"Checksum mismatch in downloaded {name}.")
    cache.mkdir(parents=True, exist_ok=True)
    atomic_write(path, raw)
    return raw


def atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        temp.write_bytes(content)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def unpack_nrrd(raw: bytes, kind: str) -> bytes:
    header, compressed = raw.split(b"\n\n", 1)
    fields = dict(
        line.split(": ", 1)
        for line in header.decode("ascii").splitlines()
        if ": " in line
    )
    unit = 1 if kind == "volume" else 2
    expected = "uint8" if unit == 1 else "uint16"
    if (
        fields.get("sizes") != "256 256 256"
        or fields.get("type") != expected
        or fields.get("encoding") != "gzip"
        or (unit == 2 and fields.get("endian") != "little")
    ):
        raise ValueError("Unexpected source NRRD layout.")
    voxels = gzip.decompress(compressed)
    if len(voxels) != SIZE**3 * unit:
        raise ValueError("Incomplete NRRD voxel payload.")
    return voxels
