"""Reconstruct a transverse plane of PHercParis4 from the official uncompressed Zarr."""
import base64
import hashlib
import io
import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from scan_data import ROOT, atomic_write
from surface_benchmark import labels_at
from surface_example import VOLUME
from surface_grow import sample

LEVEL, SIDE, SIZE = 4, 128, 2044
DEPTH = 761  # Level-4 slice through the native guide.

PLANE_SHA256 = "79df47d71effc69f6594684793ee17e3f1c95e2019eb4ce003c1fb3901544861"
REPORT_SHA256 = "e0200b8144c0bbfb4051a45f53510b04f5c3e395d2e0ac857a2676a841e8e585"
ASSETS = ROOT / "viewer"


def overview_plane(cache, offline=False):
    """Verify the assembled level-4 slice, including the sparse Zarr fill regions."""
    cache = Path(cache) / f"{LEVEL}-z{DEPTH}.raw"
    if cache.is_file():
        raw = cache.read_bytes()
    else:
        if offline:
            raise FileNotFoundError(cache)
        z, section = divmod(DEPTH, SIDE)
        length = SIDE**2
        start = section * length
        stop = start + length - 1

        def tile(i):
            y, x = divmod(i, 16)
            req = urllib.request.Request(f"{VOLUME}/{LEVEL}/{z}/{y}/{x}",
                                         headers={"Range": f"bytes={start}-{stop}"})
            for attempt in range(3):
                try:
                    with urllib.request.urlopen(req, timeout=25) as r:
                        if r.status == 206 and r.headers.get("Content-Range") == f"bytes {start}-{stop}/{SIDE**3}":
                            data = r.read(length + 1)
                        elif r.status == 200:
                            data = r.read(SIDE**3 + 1)[start:stop+1]
                        else:
                            raise ValueError(f"Wrong byte range for tile {i}")
                        if len(data) != length:
                            raise ValueError(f"Wrong tile size for tile {i}")
                        return data
                except OSError as e:
                    if isinstance(e, urllib.error.HTTPError) and e.code == 404:
                        return bytes(length)
                    if attempt == 2:
                        raise

        with ThreadPoolExecutor(max_workers=12) as pool:
            tiles = np.frombuffer(b"".join(pool.map(tile, range(256))), np.uint8)
        image = tiles.reshape(16, 16, SIDE, SIDE).transpose(0, 2, 1, 3).reshape(2048, 2048)
        raw = image[:SIZE, :SIZE].tobytes()
    if hashlib.sha256(raw).hexdigest() != PLANE_SHA256:
        raise ValueError("Unexpected Scroll 1 overview. Check the source version or cached bytes.")
    if not cache.exists():
        atomic_write(cache, raw)
    return np.frombuffer(raw, np.uint8).reshape(SIZE, SIZE)


def plane_source(array):
    """A single monotone CT display window, stored losslessly as an indexed PNG."""
    coordinate = np.arange(256, dtype=float)
    density = np.clip((coordinate - 43) / 100, 0, 1) ** 1.35
    colors = np.array([16, 17, 16]) + np.outer(density, [238, 229, 210])
    indexed = Image.new("P", (array.shape[1], array.shape[0]))
    indexed.frombytes(array.tobytes())
    indexed.putpalette(np.rint(colors).astype("u1").tobytes())
    output = io.BytesIO()
    indexed.save(output, format="PNG")
    return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def contact_codes(found, sheet, eligible):
    """Preserve nearest-voxel decisions from unrounded vertices in column-major order."""
    codes = np.where(found == sheet, b"t", np.where(found > 0, b"w", b"m"))
    return np.where(eligible, codes, b"-").T.tobytes().decode("ascii")


def replay_context(volume, labels, sheet, rail, normal, side):
    """Re-sample a wider field around the same rays without growing the evaluated area."""
    width, radius = 36, 24
    offsets = (np.arange(-radius, radius + 1)[:, None, None] * normal
               + np.arange(-width, width + 1)[:, None] * side)
    points = rail[:, None, None, :] + offsets
    image = np.nan_to_num(np.rint(sample(volume, points))).astype("u1")
    found = labels_at(labels, points)
    mask = np.where(found == sheet, 1, np.where(found > 0, 2, 0)).astype("u1")
    return {"width": width, "radius": radius, "ct": base64.b64encode(image.tobytes()).decode("ascii"),
            "labels": base64.b64encode(mask.tobytes()).decode("ascii"),
            "window": np.percentile(image, [2, 99.5]).tolist()}


def panel_json():
    """Use the exact final report without loading the independent scans again."""
    raw = (ROOT / "docs/surface-spatial-fresh.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != REPORT_SHA256:
        raise ValueError("The independent results differ from the published v5 report.")
    return json.dumps(json.loads(raw), separators=(",", ":")).replace("<", "\\u003c")


def mount_exhibit(page, plane):
    """Add the offline exhibition only to the spatial demo, leaving the standalone inspector intact."""
    def read(name):
        return (ASSETS / name).read_text(encoding="utf-8")

    names = ("cover", "film", "evidence")
    gallery = read("exhibit.html")
    for name in names:
        gallery += f'<main class="gallery" id="{name}" tabindex="-1" hidden>{read(name + ".html")}</main>'
    gallery = gallery.replace("__PLANE__", plane_source(plane))
    gallery += f'<script id="panel" type="application/json">{panel_json()}</script>'
    gallery += '<div id="lab" tabindex="-1" hidden>'
    css = "\n".join(read(name + ".css") for name in ("exhibit", *names))
    for name in ("dm", "news", "news-italic"):
        woff = (ASSETS / "type" / (name + ".woff2")).read_bytes()
        css = css.replace("__" + name + "__", base64.b64encode(woff).decode("ascii"))
    licenses = "\n".join(read("type/" + name + "-OFL.txt") for name in ("dmsans", "newsreader"))
    style = f'<style>/* {licenses} */\n{css}</style>'
    return (page.replace("<!-- exhibit styles -->", style)
            .replace("<!-- exhibit start -->", gallery)
            .replace("<!-- exhibit end -->", "</div>")
            .replace("<!-- exhibit logic -->", "<script>" + read("exhibit.js") + "</script>"))
