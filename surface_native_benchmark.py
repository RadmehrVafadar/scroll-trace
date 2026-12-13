"""Compare with the official VC3D GrowPatch on matching physical rays."""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from scan_data import CUBE, ROOT, SIZE, SOURCE, SURFACE_TEST, atomic_write, unpack_nrrd
from surface_benchmark import HOLDOUT, STEP, WIDTH, guides, labels_at, load_pair
from surface_grow import grow, unit, write_tifxyz

SEMANTIC_HASHES = {
    **{key: row["semantic"] for key, row in SURFACE_TEST.items() if "semantic" in row},
    CUBE: "3fb97981b9d474027edc17033bf1d117cb982240caa44c5aa1d4fa07270f66ec",
    "02256_02512_04816": "c571bbe7fa25050f18585a1123cb2a3436cc6d0b87a977c640306adbd2d66b99",
    "07632_03024_04304": "7999a8da2aa6459d54bf0827b61a425751aaaa234f43625b6507d76927517c62",
    "08656_04304_04048": "49133783bf7ba14a2084e960925ee6c8eac80a643452882a7febdebad6987396",
    "10448_02512_02256": "7d866103a90852979ea0b3b982967e4b9be485c6f49f10ae9892b36565c1f92c",
}


def semantic_mask(region, offline):
    cache = ROOT / ".scan-cache" / f"{region}_semantic.nrrd"
    if cache.exists():
        raw = cache.read_bytes()
    else:
        if offline:
            raise FileNotFoundError(cache)
        source = SOURCE.replace("instance-labels-harmonized/", "semantic-labels/")
        with urllib.request.urlopen(f"{source}{region}/{region}_mask.nrrd", timeout=90) as reply:
            raw = reply.read()
    if hashlib.sha256(raw).hexdigest() != SEMANTIC_HASHES[region]:
        raise ValueError(f"Semantic mask checksum mismatch for {region}.")
    if not cache.exists():
        atomic_write(cache, raw)
    return np.frombuffer(unpack_nrrd(raw, "volume"), np.uint8).reshape((SIZE,) * 3)


def write_volume(path, data, region):
    """Write the supplied ROI as a local VC3D-compatible OME-Zarr v2 group."""
    import zarr

    g = zarr.open_group(str(path), mode="w", zarr_format=2)
    g.create_array("0", data=data, chunks=(128,) * 3, compressors=None)
    g.attrs["multiscales"] = [{"version": "0.4",
        "axes": [{"name": a, "type": "space", "unit": "micrometer"} for a in "zyx"],
        "datasets": [{"path": "0", "coordinateTransformations": [
            {"type": "scale", "scale": [7.91] * 3}]}]}]
    meta = {"uuid": region, "name": region, "type": "vol", "format": "zarr",
            "voxelsize": 7.91, "width": SIZE, "height": SIZE, "slices": SIZE}
    (path / "meta.json").write_text(json.dumps(meta), encoding="utf-8")


def read_mesh(path):
    planes = []
    for axis in "xyz":
        with Image.open(path / f"{axis}.tif") as im:
            planes.append(np.asarray(im, dtype=float))
    mesh = np.stack(planes, axis=-1)
    with Image.open(path / "mask.tif") as im:
        mesh[np.asarray(im) == 0] = np.nan
    return mesh


def intersect_rays(mesh, base, normal, tangent):
    """Intersect in scan space. When a fold covers a ray twice, use its nearer hit."""
    quad = np.stack((mesh[:-1, :-1], mesh[:-1, 1:], mesh[1:, 1:], mesh[1:, :-1]), axis=-2)
    quad = quad[np.isfinite(quad).all(axis=(-2, -1))]
    tri = np.concatenate((quad[:, [0, 1, 2]], quad[:, [0, 2, 3]]))
    result = np.full_like(base, np.nan)
    if not len(tri):
        return result
    basis = np.array([tangent, unit(np.cross(tangent, normal)), normal]).T
    tri = tri @ basis
    a = tri[:, 0]
    b, c = tri[:, 1] - a, tri[:, 2] - a
    lower, upper = tri[:, :, :2].min(axis=1) - 1e-5, tri[:, :, :2].max(axis=1) + 1e-5
    det = b[:, 0] * c[:, 1] - b[:, 1] * c[:, 0]
    for idx, (x, y, z) in enumerate((base @ basis).reshape(-1, 3)):
        hits = np.flatnonzero((abs(det) > 1e-8) & (lower[:, 0] <= x) & (x <= upper[:, 0])
                              & (lower[:, 1] <= y) & (y <= upper[:, 1]))
        dx, dy = x - a[hits, 0], y - a[hits, 1]
        u = (dx * c[hits, 1] - dy * c[hits, 0]) / det[hits]
        v = (b[hits, 0] * dy - b[hits, 1] * dx) / det[hits]
        inside = (u >= -1e-5) & (v >= -1e-5) & (u + v <= 1 + 1e-5)
        dz = (a[hits, 2] + b[hits, 2] * u + c[hits, 2] * v - z)[inside]
        if len(dz) and abs(dz).min() <= WIDTH:
            result.reshape(-1, 3)[idx] = base.reshape(-1, 3)[idx] + dz[abs(dz).argmin()] * normal
    return result


def native_command(binary, args, folder):
    log = subprocess.run([str(binary), *map(str, args)], check=False, cwd=folder, capture_output=True,
                         text=True, errors="replace", env={**os.environ, "OMP_NUM_THREADS": "1"})
    if log.returncode:
        raise RuntimeError(f"{binary.name} failed ({log.returncode})\n{log.stdout[-1800:]}\n{log.stderr[-1800:]}")
    return log.stdout + log.stderr


def run_region(region, bin_dir, offline, workers, development, *, evaluate=None):
    ct, labels = load_pair(region, offline)
    seeds = list(guides(labels))
    selected = np.linspace(0, len(seeds) - 1, min(2 if development else 8, len(seeds))).round().astype(int)
    suffix = ".exe" if os.name == "nt" else ""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        prediction = root / "prediction.zarr"
        write_volume(prediction, np.where(semantic_mask(region, offline) > 0, 255, 0).astype("u1"), region)
        grids = root / "normal_grids"
        native_command(bin_dir / f"vc_gen_normalgrids{suffix}",
                       ["-i", prediction, "-o", grids, "--spiral-step", STEP, "--threshold", 1,
                        "--io-threads", 1, "--preview-every", 0], root)
        params = {"mode": "seed", "cache_size": 64000000, "thread_limit": 1, "generations": 17,
                  "normal_grid_path": str(grids), "step_size": STEP, "min_area_cm": 0, "voxelsize": 7.91}
        config = root / "params.json"
        config.write_text(json.dumps(params), encoding="utf-8")

        def compare(index):
            sheet, rail = seeds[index]
            grown, base, _, normal = grow(ct, rail, WIDTH, STEP, comparisons=True)
            middle = len(base) // 2
            seed = base[middle - 1:middle + 2]
            run_dir = root / str(index)
            write_tifxyz(run_dir / "seed", seed, STEP)
            Image.fromarray(np.ones(seed.shape[:2], dtype=np.uint16)).save(run_dir / "seed/generations.tif")
            out = run_dir / "out"
            log = native_command(bin_dir / f"vc_grow_seg_from_seed{suffix}",
                                 ["-v", prediction, "-t", out, "-p", config, "--resume", run_dir / "seed",
                                  "--resume-opt", "skip", "--rng-seed", 7, "--segment-name", "comparison"], run_dir)
            if "Loaded normal grid" not in log:
                raise RuntimeError("The native comparison did not load the predicted-surface normal grids.")
            reference = intersect_rays(read_mesh(out), base, normal, unit(rail[-1] - rail[0]))
            if evaluate is not None:
                return evaluate(int(index), ct, labels, sheet, rail, base, normal, grown, reference)
            corridor = base[:, :, None, :] + np.arange(-WIDTH, WIDTH + 1)[None, None, :, None] * normal
            eligible = (labels_at(labels, corridor) == sheet).any(axis=-1)
            eligible[middle - 1:middle + 2] = False
            common = eligible & np.isfinite(reference).all(axis=-1) & np.isfinite(grown).all(axis=-1)
            result = {"index": int(index), "sheet": sheet, "seed_xyz": rail.tolist(),
                      "eligible": int(eligible.sum()), "common": int(common.sum())}
            for name, surf in (("growpatch", reference), ("grown", grown)):
                found = labels_at(labels, surf)
                result[name] = {"target_all": int(((found == sheet) & eligible).sum()),
                                "outside_all": int(((found < 0) & eligible).sum()),
                                "target_common": int(((found == sheet) & common).sum()),
                                "other_common": int(((found > 0) & (found != sheet) & common).sum())}
            return result

        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(compare, selected))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("split", choices=("development", "holdout"))
    p.add_argument("--bin-dir", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    if args.jobs < 1:
        p.error("--jobs must be positive")
    result = {"normal_grid_spiral_step": STEP, "random_seed": 7, "regions": {}, "unavailable": {}}
    for region in ((CUBE,) if args.split == "development" else HOLDOUT):
        if region not in SEMANTIC_HASHES:
            result["unavailable"][region] = "No matching public semantic mask in the source directory."
            continue
        charts = run_region(region, args.bin_dir.resolve(), args.offline, args.jobs, args.split == "development")
        result["regions"][region] = charts
        print(region, len(charts), "charts,", sum(t["common"] for t in charts), "common sites", flush=True)
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
