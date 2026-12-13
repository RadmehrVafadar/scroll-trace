"""Rebuild the Scroll 1 surface and its inspection image from eight public CT chunks."""

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from scan_data import ROOT, atomic_write
from surface_grow import grow, new_directory, sample, write_tifxyz

VOLUME_ID = "20260411134726"
VOLUME = "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHercParis4/volumes/20260411134726-2.400um-0.2m-78keV-masked.zarr"
GUIDE = np.array([
    [11841.2607421875, 14902.732421875, 12218.986328125],
    [11863.0546875, 14915.216796875, 12198.3876953125],
    [11866.2734375, 14924.5185546875, 12169.328125],
    [11868.9951171875, 14930.3935546875, 12141.7060546875],
])
CHUNKS = {
    (94, 116, 92): "809e797c551e39c7ea7c608382f0c290a70f4f06607a04f326904efde6fe0ee7",
    (94, 116, 93): "f91aaa1acc78ca5089c8e6dc7295be1a5ea2c09e4874c8ef451661d13627ecca",
    (94, 117, 92): "32a8c1f5da449a9fe29e0259093112c3176c6307cd70dcd597f68e0d38407d2c",
    (94, 117, 93): "82df2c641a505dfe2fd56ac423351a1fe97fbcd0b2c2f96a08e66ed120721633",
    (95, 116, 92): "46245d7845defd72f6ca5fc0ea150166c30c98edf1a9c1bb5f840dc05a44369d",
    (95, 116, 93): "75070c35458449073550309113b45e2cb6f4fe4a58632af9200f4370b2d04aba",
    (95, 117, 92): "7029602f5cdfde643ccebe6900c1292c29d20549713f39884f61ada01b0c8ce4",
    (95, 117, 93): "3efe0ce9e1bd4ec33879c58065afc7c20920396bfdeaf3b4b094ee12a3732653",
}
VOXEL_UM = 2.4
HALF_WIDTH, STEP = 48, 2


def load_scan(cache, offline):
    ct = np.empty((256, 256, 256), dtype=np.uint8)
    start = np.array([94, 116, 92])
    for cell, expected in CHUNKS.items():
        key = "/".join(map(str, cell))
        target = cache / "0" / key
        if target.is_file():
            raw = target.read_bytes()
        else:
            if offline:
                raise FileNotFoundError(target)
            with urllib.request.urlopen(f"{VOLUME}/0/{key}", timeout=90) as response:
                raw = response.read(128**3 + 1)
        if len(raw) != 128**3 or hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"Unexpected native CT chunk {key}.")
        if not target.exists():
            atomic_write(target, raw)
        low = (np.array(cell) - start) * 128
        cut = tuple(slice(a, a + 128) for a in low)
        ct[cut] = np.frombuffer(raw, dtype=np.uint8).reshape((128,) * 3)
    return ct, start[::-1] * 128


def grayscale(pixels):
    return Image.fromarray(np.clip((np.nan_to_num(pixels) - 26) * (255 / 129), 0, 255).astype("u1"))


def area(mesh):
    a, b, c, d = mesh[:-1, :-1], mesh[:-1, 1:], mesh[1:, 1:], mesh[1:, :-1]
    triangles = np.linalg.norm(np.cross(b - a, c - a), axis=-1) + np.linalg.norm(np.cross(c - a, d - a), axis=-1)
    return float(np.nansum(triangles) * 0.5 * (VOXEL_UM / 1000) ** 2)


def inspection(ct, mesh, flat, normal, folder):
    # Identical physical depth, contrast, axes and interpolation in both displays.
    def face(surface):
        rows, cols = surface.shape[:2]
        v, u = np.meshgrid(np.linspace(0, rows - 1, STEP * (rows - 1) + 1),
                           np.linspace(0, cols - 1, STEP * (cols - 1) + 1), indexing="ij")
        i, j = np.minimum(v.astype(int), rows - 2), np.minimum(u.astype(int), cols - 2)
        fv, fu = (v - i)[..., None], (u - j)[..., None]
        dense = ((1 - fv) * ((1 - fu) * surface[i, j] + fu * surface[i, j + 1])
                 + fv * ((1 - fu) * surface[i + 1, j] + fu * surface[i + 1, j + 1]))
        return sample(ct, dense + 5 * normal)

    grown_face, flat_face = face(mesh), face(flat)
    Image.fromarray(grown_face.astype("float32")).save(folder / "surface-render.tif")
    plate = Image.new("RGB", (1000, 790), "#f7f8f5")
    pen = ImageDraw.Draw(plate)
    ink = "#182625"

    def label(x, y, words, size=18, color=ink):
        pen.text((x, y), words, font=ImageFont.load_default(size=size), fill=color)

    label(35, 18, "Scroll 1 | Surface grown from four marks", 32)
    label(36, 61, "PHercParis4  /  2.4-micron CT  /  Same display window throughout", 18)
    for i, (title, face) in enumerate((("Straight extension", flat_face), ("CT-guided surface", grown_face))):
        x = 38 + 330 * i
        label(x, 103, title, 20)
        plate.paste(grayscale(face).resize((294, 280), Image.Resampling.BILINEAR), (x, 137))
    label(696, 158, "Face of the sheet", 22)
    label(696, 201, "Both views sample the scan", 16)
    label(696, 226, "12 microns into the papyrus", 16)
    label(696, 251, "along the seed normal.", 16)
    label(696, 303, "The field spans about", 16)
    label(696, 328, "0.22 by 0.23 mm.", 16)
    bar_x, bar_y = 700, 358
    bar = round(280 * 50 / (2 * HALF_WIDTH * VOXEL_UM))
    pen.line((bar_x, bar_y, bar_x, bar_y + bar), fill=ink, width=3)
    for end in (bar_y, bar_y + bar):
        pen.line((bar_x - 3, end, bar_x + 3, end), fill=ink)
    label(714, 380, "50 microns across the sheet", 15)
    label(36, 443, "Cross-sections at one quarter, one half and three quarters of the guide", 20)
    label(36, 479, "Original CT", 15)
    label(36, 615, "Surface on the same CT", 15)
    limit = max(17, int(np.ceil(np.nanmax(np.abs((mesh - flat) @ normal)))) + 4)
    for i, f in enumerate((0.25, 0.50, 0.75)):
        col = round(f * (mesh.shape[1] - 1))
        scales = (290, 105)
        v = np.linspace(0, len(mesh) - 1, scales[0])
        base = np.stack([np.interp(v, np.arange(len(mesh)), flat[:, col, k]) for k in range(3)], axis=-1)
        h = np.linspace(limit, -limit, scales[1])
        image = grayscale(sample(ct, base[None] + h[:, None, None] * normal)).convert("RGB")
        x = 36 + i * 315
        plate.paste(image, (x, 503))
        depth = (mesh[:, col] - flat[:, col]) @ normal
        on_image = (limit - np.interp(v, np.arange(len(mesh)), depth)) * (scales[1] - 1) / (2 * limit)
        overlay = ImageDraw.Draw(image)
        overlay.line([(j, float(y)) for j, y in enumerate(on_image)], fill="#62e1cb", width=2)
        plate.paste(image, (x, 639))
    label(36, 760, "The colored line is the mesh intersection. The gray pixels come from the original CT.", 15)
    plate.save(folder / "surface-check.png")


def make_example(out, cache, offline, mode="profile"):
    if out.exists():
        raise FileExistsError(f"Choose a new output directory: {out}")
    ct, origin = load_scan(cache, offline)
    mesh, flat, _, normal = grow(ct, GUIDE - origin, HALF_WIDTH, STEP, comparisons=True, mode=mode)
    if not np.isfinite(mesh).all():
        raise ValueError("The example has missing scan support.")
    with new_directory(out) as result:
        write_tifxyz(result / "scroll1-sheet", mesh, STEP, origin)
        inspection(ct, mesh, flat, normal, result)
        note = {"mode": mode, "scroll": "PHercParis4", "volume": VOLUME_ID, "ct_url": VOLUME,
                "voxel_um": VOXEL_UM, "source": "VC3D local trace revision 27, marks 1 through 4",
                "control_points": [{"xyz": row.tolist()} for row in GUIDE],
                "shape": list(mesh.shape[:2]), "area_mm2": area(mesh),
                "interpretation": "Candidate sheet surface within a previously mapped region."}
        (result / "example.json").write_text(json.dumps(note, indent=2) + "\n", encoding="utf-8")
    return note


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--cache", type=Path, default=ROOT / ".scan-cache" / "paris4-native.zarr",
                   help="Level-0 Zarr root or an empty directory for the verified example chunks")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--mode", choices=("profile", "ridge"), default="profile")
    args = p.parse_args()
    print(json.dumps(make_example(args.output, args.cache, args.offline, args.mode), indent=2))


if __name__ == "__main__":
    main()
