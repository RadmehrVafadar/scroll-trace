"""Rebuild a 2.4 µm Scroll 1 patch, its TIFXYZ export and a portable CT inspection desk."""

import argparse
import base64
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from scan_data import ROOT
from surface_benchmark import STEP, WIDTH, eligible_rays, labels_at, load_pair
from surface_example import (
    GUIDE,
    HALF_WIDTH,
    VOLUME,
    VOXEL_UM,
    area,
    grayscale,
    load_scan,
)
from surface_grow import grow, new_directory, refine, sample, unit, write_tifxyz
from surface_native_benchmark import read_mesh

# XYZ relative to the verified eight-chunk crop, in slice 128. Distinct from the VC3D edge marks.
WIDE = np.array([[70, 80, 128], [116, 93, 128], [162, 108, 128], [208, 125, 128]])
WIDE_WIDTH = 76


def encode(array):
    return base64.b64encode(np.ascontiguousarray(array, dtype=np.uint8)).decode("ascii")


def inspection_case(name, description, volume, origin, points, width, step, mode, *,
                    spacing=None, labels=None, sheet=None, expected=None, prepared=None):
    """Sample the actual scan on normal rays shared by every displayed method."""
    if volume.dtype != np.uint8:
        raise ValueError("Interactive review requires an 8-bit volume.")
    if prepared is None:
        profile, base, _, normal = grow(volume, points, width, step, comparisons=True)
        center, cautious, flow = refine(volume, profile, base, normal, width, step)
        meshes = {"center": center, "cautious": cautious, "profile": profile, "flow": flow}
        if mode == "ridge":
            from surface_ridge import track_surface

            meshes["ridge"] = track_surface(volume, profile, base, normal, width, step)
    else:
        base, normal, meshes = prepared
    rows, cols = base.shape[:2]
    middle = rows // 2
    rail = base[middle]
    tangent = unit(rail[-1] - rail[0])
    side = unit(np.cross(tangent, normal))
    frame = np.stack([tangent, side, normal], axis=1)
    center_point = rail[cols // 2]
    local = (rail - center_point) @ frame
    marks = np.r_[0, np.cumsum(np.ceil(np.linalg.norm(np.diff(points, axis=0), axis=1) / step).astype(int))]
    record = {"name": name, "description": description, "width": width, "rows": rows, "cols": cols,
              "rail": local.round(6).tolist(), "basis": frame.tolist(), "origin": (center_point + origin).tolist(),
              "marks": marks.tolist(), "mode": mode, "spacing": spacing, "column": cols // 2, "methods": {}}
    # Store millivoxel offsets. null distinguishes a missing vertex from a real zero.
    max_depth = 0
    if labels is not None:
        eligible = eligible_rays(labels, sheet, base, normal)
        record.update(sheet=sheet, eligible=int(eligible.sum()))
    for key, mesh in meshes.items():
        heights = (mesh - base) @ normal
        valid = np.isfinite(heights)
        max_depth = max(max_depth, np.max(abs(heights[valid]), initial=0))
        values = np.where(valid, heights.round(3).astype(object), None)
        item = {"heights": values.T.ravel().tolist(), "vertices": int(valid.sum())}
        if labels is not None:
            found = labels_at(labels, mesh)
            good = (found == sheet) & eligible
            wrong = (found > 0) & (found != sheet) & eligible
            item.update(hits=int(good.sum()), wrong=int(wrong.sum()), blank=int((eligible & ~valid).sum()))
            if mode == "spatial":
                from surface_exhibit import contact_codes
                item["verdict"] = contact_codes(found, sheet, eligible)
            if expected and (item["hits"], item["wrong"]) != (expected[key]["target"], expected[key]["other_sheet"]):
                raise ValueError("Displayed surface disagrees with the measured chart.")
            if key == "center":
                full = good
                if wrong.any():
                    record["column"] = int(wrong.sum(axis=0).argmax())
            if key == "profile" and not record["methods"]["center"]["wrong"]:
                record["column"] = int((full.sum(axis=0) - good.sum(axis=0)).argmax())
        record["methods"][key] = item

    radius = max(int(np.ceil(max_depth)) + 12, round(width * .53))
    record["radius"] = radius
    # Chunking avoids materializing a full 4D coordinate array on wide examples.
    section = (np.arange(-radius, radius + 1)[:, None, None] * normal
               + np.arange(-width, width + 1)[:, None] * side)
    images, masks = [], []
    for start in range(0, cols, 8):
        xyz = rail[start:start + 8, None, None] + section
        pixels = sample(volume, xyz)
        images.append(np.nan_to_num(np.rint(pixels)).astype("u1"))
        if labels is not None:
            ids = labels_at(labels, xyz)
            masks.append(np.where(ids == sheet, 1, np.where(ids > 0, 2, 0)))
    stack = np.concatenate(images)
    record["ct"] = encode(stack)
    record["window"] = np.percentile(stack, [2, 99.5]).tolist()
    if masks:
        record["labels"] = encode(np.concatenate(masks))
    if mode == "spatial" and labels is not None:
        from surface_exhibit import replay_context
        record["scene"] = replay_context(volume, labels, sheet, rail, normal, side)
    return record, meshes[mode]


def review_html(cases):
    folder = ROOT / "viewer"
    page = (folder / "surface.html").read_text(encoding="utf-8")
    for tag, suffix in (("CSS", "css"), ("JS", "js")):
        page = page.replace(f"__{tag}__", (folder / f"surface.{suffix}").read_text(encoding="utf-8"))
    data = json.dumps(cases, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    return page.replace("__CASES__", data)


def examples(details, offline):
    records = [(region, row) for region, rows in details["ct"].items() for row in rows if row["eligible"]]

    def gain(pair):
        counts = pair[1]["methods"]
        return counts["center"]["target"] - counts["profile"]["target"]

    ranked = sorted(records, key=gain)
    worst = max(records, key=lambda pair: pair[1]["methods"]["center"]["other_sheet"])
    for title, (region, row) in (("Largest gain", ranked[-1]), ("Median gain", ranked[len(ranked) // 2]),
                                 ("Worst drift", worst)):
        ct, labels = load_pair(region, offline)
        origin = np.zeros(3)  # Labeled examples use the benchmark's local XYZ frame.
        sheet = row["sheet"]
        label = f"Region {region} · Guide {row['index']} · Target sheet {sheet}"
        if title == "Worst drift":
            label += " · Most wrong-sheet contacts"
        case, _ = inspection_case(title, label,
                                  ct, origin, np.array(row["seed_xyz"]), WIDTH, STEP, "center",
                                  spacing=7.91, labels=labels, sheet=sheet, expected=row["methods"])
        yield case


def depth_plate(ct, mesh, normal, folder):
    """Draw a fixed-window CT plate from the exported coordinates, with no inferred texture."""
    rows, cols = mesh.shape[:2]
    # Linear midpoint interpolation doubles the grid sampling on each axis.
    dense = np.empty((2 * rows - 1, 2 * cols - 1, 3))
    dense[::2, ::2] = mesh
    dense[1::2, ::2] = (mesh[:-1] + mesh[1:]) / 2
    dense[:, 1::2] = (dense[:, :-1:2] + dense[:, 2::2]) / 2
    plate = Image.new("RGB", (1360, 1164), "#f8f8f5")
    pen = ImageDraw.Draw(plate)

    def label(x, y, value, size=20):
        pen.text((x, y), value, fill="#252824", font=ImageFont.load_default(size=size))

    label(32, 24, "Scroll 1    /    Texture through the sheet", 34)
    label(32, 76, f"PHercParis4    ·    {VOXEL_UM} micron CT    ·    {cols} by {rows} vertices    ·    "
                  f"{area(mesh):.3f} square millimeters    ·    Candidate surface")
    slices = []
    for i, offset in enumerate((-8, 0, 8)):
        x = 32 + 436 * i
        pixels = sample(ct, dense + offset * normal)
        slices.append(Image.fromarray(pixels))
        label(x, 128, f"Offset {offset:+d} voxels" if offset else "Mesh center", 22)
        plate.paste(grayscale(pixels).resize((424, 435), Image.Resampling.BILINEAR), (x, 166))
    slices[0].save(folder / "depths.tif", save_all=True, append_images=slices[1:])
    label(32, 636, "Six cuts across the exported surface", 28)
    label(32, 680, "Each pair uses the same CT pixels. The lower cut adds the mesh in green. Sections are numbered from 1.")
    # Each column passes through the seed row on the fixed guide normal.
    for i, col in enumerate(np.linspace(0, cols - 1, 6).round().astype(int)):
        line = dense[:, 2 * col]
        rel = line - line[len(line) // 2]
        depth = rel @ normal
        limit = 52
        scan = sample(ct, line + (np.arange(-limit, limit + 1)[:, None] - depth)[..., None] * normal)
        section = grayscale(scan).convert("RGB").resize((206, 142), Image.Resampling.BILINEAR)
        x = 32 + i * 218
        label(x, 736, f"Section {col + 1}")
        plate.paste(section, (x, 770))
        trace = [((j + .5) * 206 / len(line) - .5, (h + limit + .5) * 142 / len(scan) - .5)
                 for j, h in enumerate(depth)]
        overlay = ImageDraw.Draw(section)
        overlay.line(trace, "#132924", width=4)
        overlay.line(trace, "#49ffcc", width=2)
        plate.paste(section, (x, 920))
    label(32, 1096, "All images use one CT window. Bright linear patterns are visible in the face views. No ink or text is inferred.")
    plate.save(folder / "cross-sections.png")


def make_review(out, cache, offline, details=None):
    with new_directory(out) as folder:
        ct, origin = load_scan(cache, offline)
        wide, mesh = inspection_case("Wide patch", "Four marks near the middle of a visible band on Scroll 1.",
                                     ct, origin, WIDE, WIDE_WIDTH, STEP, "center", spacing=VOXEL_UM)
        edge, _ = inspection_case("Original trace", "The first four marks from the VC3D edge trace on Scroll 1.",
                                  ct, origin, GUIDE - origin, HALF_WIDTH, STEP, "profile", spacing=VOXEL_UM)
        cases = [wide, edge]
        if details:
            cases.extend(examples(json.loads(details.read_text(encoding="utf-8")), offline))
        write_tifxyz(folder / "scroll1-wide", mesh, STEP, origin)
        exported = read_mesh(folder / "scroll1-wide") - origin
        depth_plate(ct, exported, np.array(wide["basis"])[:, 2], folder)
        note = {"source": VOLUME, "voxel_um": VOXEL_UM, "half_width": WIDE_WIDTH, "step": STEP,
                "mode": "center", "control_points": [{"xyz": p.tolist()} for p in WIDE + origin],
                "area_mm2": area(mesh), "shape": list(mesh.shape[:2])}
        (folder / "guide.json").write_text(json.dumps(note, indent=2) + "\n", encoding="utf-8")
        (folder / "review.html").write_text(review_html(cases), encoding="utf-8")
    return note


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path, help="New directory for the mesh, guide and offline viewer")
    p.add_argument("--cache", type=Path, default=ROOT / ".scan-cache" / "paris4-native.zarr")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--details", type=Path, help="Add labeled examples from surface_validation.py --details")
    args = p.parse_args()
    print(make_review(args.output, args.cache, args.offline, args.details))


if __name__ == "__main__":
    main()
