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
    "00768_02152_03536": {
        "volume": "25f93185444ebe9133b867566bc64cb3c7e0a0d1ec0bf2fc06ff45d0a73992eb",
        "mask": "9bf0863995c711cab4d2514b9b2fd4fd953514e17fe343970fc4fc1667ae50a3",
    },
    "09168_02512_02768": {
        "volume": "bb624fed515e49a25a24eb88dd53a8d5292d1878df9581a9401ab1f14fa500f8",
        "mask": "1b808d95e661752737152b7f3b9cc55f20d46fa4612da56d045c6aae167f860f",
    },
    "02256_02000_02000": {
        "volume": "3e3e69713a71a270aa3907159d31f5c6698017eb72bd60ba2bfb4fbf58bbc251",
        "mask": "eb07ead884b774d2a9db1df6cb39e0708bb3f9583bef9f52c96a7ca7857b700a",
    },
    "01024_02152_04048": {
        "volume": "f31d9374d7d2be4eba85a96fc241c5e20072540ec1bb98fd1227ff1b7b4f65bb",
        "mask": "368ee5ad0080a5a2155406fdca5c43070758af70b71f653b0fb1dc195e4b3daa",
    },
    "02000_02000_02000": {
        "volume": "3725a0283223ba3eadc3faebfe9ee16897e20c836786d58a5a07000bd88f9322",
        "mask": "ae0856d3953d3560f6bcfdb76c46555fd560fac66100e76028cf6bce2bef5223",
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
    voxel_type = fields.get("type")
    if voxel_type == "unsigned short":
        voxel_type = "uint16"
    allowed = ("uint8", "unsigned char", "uint16") if kind == "volume" else ("uint16",)
    unit = 2 if voxel_type == "uint16" else 1
    if (
        fields.get("sizes") != f"{SIZE} {SIZE} {SIZE}"
        or voxel_type not in allowed
        or fields.get("encoding") != "gzip"
        or (unit == 2 and fields.get("endian") != "little")
    ):
        raise ValueError("Unexpected source NRRD layout.")
    voxels = gzip.decompress(compressed)
    if len(voxels) != SIZE**3 * unit:
        raise ValueError("Incomplete NRRD voxel payload.")
    # The tracker and its fitted texture model operate on the full uint8 scale.
    return voxels[1::2] if kind == "volume" and unit == 2 else voxels
