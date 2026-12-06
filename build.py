"""Build the standalone Scroll Trace replay with the Python standard library."""

import argparse
import base64
import hashlib
import json
import struct
import zlib
from pathlib import Path

from detector import (
    DEFAULT_THRESHOLD,
    GAP_THRESHOLD,
    classify,
    gap_score,
    step_sizes,
    track,
)
from evaluate import FRESH, HOLDOUTS
from scan_data import CUBE, ROOT, SIZE, atomic_write, cube_bytes, unpack_nrrd
from texture import MODEL_PATH, TEXTURE_THRESHOLD, TextureDetector

# Fixed CT sections and tracker seeds. The focus column bookmarks the evidence.
# (title, section, first column, seed row, last column, focus column)
CASES = [
    ("Abrupt crossing", 204, 67, 231, 184, 129),
    ("Close layers", 36, 5, 135, 100, 45),
    ("Same sheet", 192, 99, 60, 219, 164),
]


def png(rows, *, palette: bytes = b"", alpha: bytes = b"") -> str:
    """Encode one gray or indexed 8-bit section for a self-contained HTML file."""

    def chunk(tag: bytes, payload: bytes) -> bytes:
        checksum = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", checksum)
        )

    width, height = len(rows[0]), len(rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 3 if palette else 0, 0, 0, 0)
    parts = [b"\x89PNG\r\n\x1a\n", chunk(b"IHDR", ihdr)]
    if palette:
        parts.extend((chunk(b"PLTE", palette), chunk(b"tRNS", alpha)))
    scanlines = b"".join(b"\x00" + row for row in rows)
    parts.extend((chunk(b"IDAT", zlib.compress(scanlines, 9)), chunk(b"IEND", b"")))
    return "data:image/png;base64," + base64.b64encode(b"".join(parts)).decode("ascii")


def make_case(spec, ct: bytes, mask: bytes, cube: str = CUBE, texture=None) -> dict:
    title, section, start, seed, stop, focus = spec
    offset = section * SIZE**2
    plane = [ct[offset + i * SIZE : offset + (i + 1) * SIZE] for i in range(SIZE)]
    rows = track(plane, start, stop, seed)
    ids = struct.unpack_from(f"<{SIZE**2}H", mask, offset * 2)
    reference = [ids[y * SIZE + x] for x, y in enumerate(rows, start=start)]
    i = focus - start
    if cube != CUBE:
        # Show the uninterrupted labeled run around this benchmark event.
        # The full window still contributes to evaluation.
        left, right = i - 1, i
        while left > 0 and reference[left - 1] == reference[i - 1]:
            left -= 1
        while right + 1 < len(reference) and reference[right + 1] == reference[i]:
            right += 1
        rows, reference = rows[left : right + 1], reference[left : right + 1]
        stop, start, i = start + right, start + left, i - left
    steps = step_sizes(rows)
    gaps = [0.0] + [
        gap_score(ct, (SIZE, SIZE, SIZE), section, start + j, rows[j - 1], rows[j])
        for j in range(1, len(rows))
    ]
    if texture is None:
        texture = TextureDetector(ct, (SIZE,) * 3)
    textures = [0.0] + [
        texture.score(section, start + j, rows[j - 1], rows[j])
        for j in range(1, len(rows))
    ]
    score, cutoff = (
        (textures[i], TEXTURE_THRESHOLD) if steps[i] <= 1 else (gaps[i], GAP_THRESHOLD)
    )
    other = next(
        (value for value in reference if value and value != reference[0]), None
    )

    # Windowing is for display only. Tracking above always uses the original uint8 CT.
    window = bytes(max(0, min(255, round((v - 45) * 255 / 175))) for v in range(256))
    ct_image = png([row.translate(window) for row in plane])
    index = bytes(1 if v == reference[0] else 2 if v == other else 0 for v in ids)
    mask_image = png(
        [index[y : y + SIZE] for y in range(0, SIZE**2, SIZE)],
        palette=bytes.fromhex("000000 49dcbd a594ff"),
        alpha=bytes((0, 140, 122)),
    )
    # Isotropic display with enough context to see nearby sheets.
    view_width = (
        168
        if cube == CUBE
        else min(256, max(64, 2 * (stop - start), 2 * (max(rows) - min(rows) + 14)))
    )
    view_height = view_width // 2
    left = max(0, min(SIZE - view_width, (start + stop - view_width) // 2))
    top = max(0, min(SIZE - view_height, (min(rows) + max(rows) - view_height) // 2))
    return {
        "title": title,
        "cube": cube,
        "section": section,
        "start": start,
        "focus": focus,
        "ys": rows,
        "steps": steps,
        "gaps": gaps,
        "textures": textures,
        "labels": reference,
        "other": other,
        "verdict": classify(reference[i - 1], reference[i], score, cutoff),
        "baselineVerdict": classify(
            reference[i - 1], reference[i], steps[i], DEFAULT_THRESHOLD
        ),
        "view": [left, top, view_width, view_height],
        "image": ct_image,
        "mask": mask_image,
    }


def build(cache: Path, output: Path, offline: bool) -> None:
    report = json.loads((ROOT / "docs/texture-results.json").read_bytes())
    if report["texture_model_sha256"] != hashlib.sha256(
        MODEL_PATH.read_bytes()
    ).hexdigest() or (
        report["step_px"],
        report["gap_percent"],
        report["texture_cutoff"],
    ) != (DEFAULT_THRESHOLD, GAP_THRESHOLD, TEXTURE_THRESHOLD):
        raise ValueError(
            "Refresh the recorded comparison with python evaluate.py --output docs/texture-results.json."
        )
    ct = unpack_nrrd(cube_bytes(cache, "volume", offline), "volume")
    mask = unpack_nrrd(cube_bytes(cache, "mask", offline), "mask")
    texture = TextureDetector(ct, (SIZE,) * 3)
    cases = [make_case(spec, ct, mask, texture=texture) for spec in CASES]
    picks = {
        HOLDOUTS[0]: [("rescued", "Test A crossing")],
        HOLDOUTS[1]: [("missed", "Test B · 1 px"), ("tiny_0_tp", "Test B · 0 px")],
        FRESH[0]: [
            ("tiny_0_fn", "Test C · 0 px miss"),
            ("tiny_fp", "Test C · false alarm"),
        ],
        FRESH[1]: [("tiny_tp", "Test D · 1 px catch")],
    }
    regions = report["regions"]
    for region in regions:
        cube = region["cube"]
        ct = unpack_nrrd(cube_bytes(cache, "volume", offline, cube), "volume")
        mask = unpack_nrrd(cube_bytes(cache, "mask", offline, cube), "mask")
        texture = TextureDetector(ct, (SIZE,) * 3)
        for kind, title in picks[cube]:
            bookmark = region["examples"][kind]
            spec = (
                title,
                bookmark["section"],
                bookmark["start"],
                bookmark["seed"],
                bookmark["stop"],
                bookmark["column"],
            )
            cases.append(make_case(spec, ct, mask, cube, texture))
    assets = ROOT / "viewer"
    page = (assets / "index.html").read_text(encoding="utf-8")
    payload = {
        "cube": CUBE,
        "threshold": DEFAULT_THRESHOLD,
        "gapThreshold": GAP_THRESHOLD,
        "textureThreshold": TEXTURE_THRESHOLD,
        "fresh": list(FRESH),
        "cases": cases,
        "regions": regions,
    }
    parts = {
        "__INLINE_CSS__": (assets / "styles.css").read_text(encoding="utf-8"),
        "__REPLAY_DATA__": json.dumps(payload, separators=(",", ":")).replace(
            "<", "\\u003c"
        ),
        "__VIEWER_JS__": (assets / "viewer.js").read_text(encoding="utf-8"),
    }
    for key, value in parts.items():
        if page.count(key) != 1:
            raise ValueError(f"Expected one template marker {key}.")
        page = page.replace(key, value)
    atomic_write(output, page.encode("utf-8"))
    for case in cases:
        i = case["focus"] - case["start"]
        print(
            f"{case['title']}: column {case['focus']}, {case['steps'][i]} px, gap {case['gaps'][i]:.2f}%, "
            f"texture {case['textures'][i]:.2f}, {case['labels'][i - 1]} -> {case['labels'][i]}, {case['verdict']}"
        )
    print(f"Open {output.resolve()} ({output.stat().st_size:,} bytes).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT / ".scan-cache")
    parser.add_argument("--output", type=Path, default=ROOT / "replay.html")
    parser.add_argument(
        "--offline", action="store_true", help="Use only the cached source files."
    )
    args = parser.parse_args()
    try:
        build(args.cache, args.output, args.offline)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Build failed: {exc}\n")
