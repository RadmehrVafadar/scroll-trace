# Growing a sheet from four marks

Scroll Trace turns an ordered line on a visible sheet into a small VC3D TIFXYZ surface.
This page covers the original profile mode and its five-region evaluation.
The [center-tracing follow-up](surface-validation.md) adds a second, wider demonstration, direct VC3D guide import, an interactive viewer and a separate 20-region comparison.

## Why

Extending a line straight across the image can leave a bending sheet.
A dark gap beside the fifth mark in the Scroll 1 example motivated working from its first four marks.
The reconstruction targets the visible papyrus layer and makes no claim about the identity of a single fiber.

## Method

The grower estimates a sheet normal from CT gradients near the guide.
It connects the fixed marks by matching short grayscale profiles along that normal, with a penalty for abrupt movement.
It then extends the surface on both sides, matching each row to the preceding row and the seed row.
The four input positions stay fixed.
Vertices without scan support are masked.
The result is a locally oriented surface with a bounded extent.

## Test protocol

The development set consists of the original replay cube and regions A and B.
The five test cube IDs were chosen from the public directory, by location, before inspecting their labels or running the method on them.
They are `00000_02408_04560`, `02256_02512_04816`, `07632_03024_04304`, `08656_04304_04048`, and `10448_02512_02256`.
Their 256-voxel boxes do not overlap one another or the ten earlier replay and detector cubes.

Each chart has four simulated clicks taken from one manual sheet ID, at 16-voxel intervals in one seed plane.
The fixed sampling grid uses all six axis orders, sections 64, 128 and 192, and starting columns 48 and 144.
Each seed comes from the center of a contiguous labeled run up to 24 voxels thick, between rows 42 and 213.
Successive seed heights must differ by at most 18 voxels.
The grower receives only CT and these four XYZ values.

Every method gets the same marks, step of two voxels, transverse half-width of 24 voxels and local normal.
The references are a straight extension, independent matching back to the seed profiles, and OpenCV dense Farnebäck optical flow between adjacent CT sections.
Comparisons score the same positions outside the seed row.
A site is eligible if the target ID occurs somewhere within 24 voxels along its normal.
Success requires the output vertex itself to land on that ID.
Zero is counted separately from landing on another labeled sheet.
Vertices from neighboring charts can overlap, so results are also broken down by cube.

The primary comparison is the percentage of eligible vertices on the intended labeled sheet.
We set an improvement criterion of a higher pooled rate than the strongest CT reference and gains in at least four of the five cubes.
We report the other-sheet counts separately because a higher target rate alone does not establish fewer sheet switches.
The additional native GrowPatch comparison uses up to eight evenly spaced chart indices per cube, chosen before reading any scores.
There the two methods are scored on the same cross-section rays outside the three rows used to initialize GrowPatch.
GrowPatch receives the published automatic semantic masks and native normal grids derived from them, while the candidate receives only CT and the four guide marks.
One holdout cube has no matching public semantic mask and is excluded from this comparison.

## Rebuild the example

Use Python 3.12 and a CPU.
The core grower uses NumPy and Pillow, with Zarr for OME-Zarr input and fsspec for public HTTP volumes.
OpenCV supplies the optical-flow comparison and the newer cautious mask.

```sh
python -m pip install -r requirements-surface.txt
python surface_example.py outputs/my-scroll1-patch
```

The example downloads eight checksummed chunks, totaling 16 MiB, from the original 2.4-micron PHercParis4 CT volume `20260411134726`.
Subsequent runs can use `--offline` or `--cache PATH` with an existing copy of that Zarr group.
Use a new output folder for each run.

- `scroll1-sheet/` holds the TIFXYZ mesh in native volume coordinates.
- `surface-check.png` compares straight and CT-guided extension, then shows original CT and mesh intersections at three fixed cross-sections.
- `surface-render.tif` contains grayscale CT sampled five native voxels along the seed normal, using one-voxel nominal spacing on the sampled face.
- `example.json` records the source volume, ordered guide points and measured surface area.

In VC3D, open the PHercParis4 2.4-micron volume and select a local writable store under **File > Stores > Show Surfaces From**.
Choose **File > Stores > Import from Folder**, select **tifxyz surfaces**, and enter the `scroll1-sheet` directory.
Use **New** beside the UUID namespace, bind to volume `20260411134726`, and enter coordinate scale `1` because the XYZ values are already native voxels.
Double-click `scroll1-sheet` in **Volume Package** and press **Ctrl+0** to fit it to the surface view.
The guide begins at native XYZ `11841.26, 14902.73, 12218.99`.
VC3D imported the surface into a local store and displayed its center at XYZ `11866.5, 14919.9, 12184.6`.
Its `vc_tifxyz2obj` converter exported 2,401 vertices and 4,608 triangles, and its native renderer produced three 98 by 98 grayscale slices at five-voxel intervals.
On the 2,304 mesh vertices that begin a rendered quad, the native central slice and an independent trilinear sample of the original CT had a median absolute difference of 1.87 on the 0 to 255 grayscale range.
The optional Windows `vc_render_tifxyz` process stayed open after writing the TIFFs on this machine.
Two separate runs produced byte-identical files, and the Python example itself finished normally.
The 49 by 49 grid covers about 0.050 mm² inside an already mapped region.
The views show local sheet structure, and the target here is the sheet surface.
This patch has no independent expert tracing, verified fiber identity, or text reading.

### Use a different guide

Supply a three-dimensional ZYX OME-Zarr group or Zarr array using a local path or public HTTP(S) URL, or supply a local NumPy `.npy` crop.
The tool reads only the padded neighborhood around the guide.
Guide coordinates are native XYZ voxels.
The example's `example.json` is a working guide file, and the grower accepts any ordered line with two or more distinct control points.
For a cropped input, pass the original XYZ coordinate of its first voxel with `--origin X Y Z`.

```sh
python surface_grow.py scan.zarr guide.json outputs/my-sheet --half-width 24 --step 2
```

This command grows the example directly from the original public volume with the same settings used in the local demonstration.
It reproduced all three coordinate TIFFs, the mask and metadata byte for byte.

```sh
python surface_grow.py "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHercParis4/volumes/20260411134726-2.400um-0.2m-78keV-masked.zarr" outputs/my-scroll1-patch/example.json outputs/streamed/scroll1-sheet --half-width 48
```

## Five-region CT results

Of 171,552 attempted points outside the seed row, 170,575 had some manually labeled target sheet inside the scoring corridor.
The remaining 977 lacked a target there and were excluded for every method.
Each percentage below uses all eligible points, including predictions on unlabeled voxels.

| Method | On intended sheet | On another labeled sheet | Unlabeled | Intended sheet |
| --- | ---: | ---: | ---: | ---: |
| Straight extension | 140,049 | 445 | 30,081 | 82.10% |
| Independent profile matching | 121,741 | 21,115 | 27,719 | 71.37% |
| Farnebäck optical flow | 150,021 | 294 | 20,260 | 87.95% |
| Four-mark surface growth | 155,142 | 370 | 15,063 | 90.95% |

| Cube (ZYX origin) | Seeded surfaces | Scored points | Optical flow | Four-mark growth | Additional target hits |
| --- | ---: | ---: | ---: | ---: | ---: |
| `00000_02408_04560` | 38 | 26,040 | 97.07% | 97.16% | 24 |
| `02256_02512_04816` | 84 | 59,137 | 78.57% | 84.00% | 3,214 |
| `07632_03024_04304` | 48 | 33,501 | 93.04% | 94.37% | 445 |
| `08656_04304_04048` | 48 | 34,534 | 88.82% | 92.21% | 1,172 |
| `10448_02512_02256` | 26 | 17,363 | 94.68% | 96.22% | 266 |

Relative to optical flow, 160 seeded surfaces improved, 31 tied and 53 lost target hits.
The main gain was fewer predictions on unlabeled voxels.
Contacts with a different labeled sheet increased from 0.172% to 0.217%.
The optional illustration shows both the largest chart-level gain and loss, taking the column with the largest difference in the same direction.
Those two cuts illustrate the behavior and all 244 surfaces enter the table.

## Native VC3D comparison

We ran the upstream GrowPatch executable on eight preselected guides in each of the four test cubes with a public semantic mask.
Each native run received the same four marks as a straight seed surface three rows wide.
For GrowPatch, the input was the public foreground prediction for that cube and normal grids calculated from it.
These historical masks also served as inputs to the organizers' manual annotation process.
This comparison describes one native configuration on those masks. [Source data provenance](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/README.txt)

After excluding the three seed rows, both surfaces crossed 20,369 of 20,420 eligible scan-space rays.
The CT-only mesh crossed all 20,420 and GrowPatch had no intersection in the scoring corridor on 51.
On this common area, four-mark growth had 241 more target hits and 51 more hits on another labeled sheet.
Of the 241 additional target hits, 191 came from the last region in the table.

| Cube | Common sites | GrowPatch on target | Four-mark growth on target | GrowPatch on another sheet | Four-mark growth on another sheet |
| --- | ---: | ---: | ---: | ---: | ---: |
| `02256_02512_04816` | 5,134 | 3,946 | 3,949 | 11 | 33 |
| `07632_03024_04304` | 5,034 | 4,879 | 4,882 | 0 | 11 |
| `08656_04304_04048` | 5,287 | 4,656 | 4,700 | 1 | 41 |
| `10448_02512_02256` | 4,914 | 4,559 | 4,750 | 22 | 0 |
| **All** | **20,369** | **18,040 (88.57%)** | **18,281 (89.75%)** | **34 (0.17%)** | **85 (0.42%)** |

Counting every eligible site, including sites outside either mesh, gives 18,040 target hits for GrowPatch and 18,315 for four-mark growth.
GrowPatch and the four-mark method can each depart from a labeled sheet locally.
The CT-only tool is most relevant when a matching prediction is unavailable. [All aggregate counts](surface-results.json)

## Reproduce the comparisons

The first run retrieves the original labeled cubes, verifies their SHA-256 hashes, and caches them under `.scan-cache`.
Add `--offline` after that.
For the native comparison, supply the directory containing the installed VC3D binaries `vc_gen_normalgrids` and `vc_grow_seg_from_seed`.
The recorded run used VC3D revision `e2dd154`, with random seed 7 and 17 growth generations. [VC3D source at the tested revision](https://github.com/ScrollPrize/villa/tree/e2dd154/volume-cartographer)

```sh
python surface_benchmark.py development --output outputs/surface-development.json
python surface_benchmark.py holdout --output outputs/surface-holdout.json
python surface_native_benchmark.py holdout --bin-dir PATH_TO_VC3D_BIN --output outputs/growpatch-holdout.json
python surface_report.py outputs/surface-holdout.json outputs/growpatch-holdout.json --output outputs/summary.json --examples outputs/heldout-cross-sections.png
python -m unittest discover -s tests -p test_surface_growth.py -v
```

The following optional commands check the mesh with native VC3D.
For `NATIVE_ZARR`, use the original level-zero PHercParis4 2.4-micron group or its official volume URL from the generated `example.json`.

```sh
vc_tifxyz2obj outputs/my-scroll1-patch/scroll1-sheet outputs/my-scroll1-patch.obj
vc_render_tifxyz -v NATIVE_ZARR -g 0 --scale 1 -s outputs/my-scroll1-patch/scroll1-sheet --strict-scale --num-slices 3 --slice-step 5 --voxel-size 2.4 --voxel-unit micrometer --cache-gb 1 --tif-output outputs/native-slices
```

The development split had 242 seeded surfaces with 165,122 eligible points.
Four-mark growth hit 136,193 targets there and optical flow hit 128,931.
Development guided the algorithm and is excluded from the five-region results.

## Scope and data

The manually labeled sheets have thickness.
A hit measures membership in a sheet, which does not identify its ideal writing surface.
The labels simulate four well-placed clicks and supply the scoring reference.
Real users may place less reliable guides, and bent-back sheets can exceed the grower's local depth range.
The experiment covers one scroll, using a separate native high-resolution scan for the four-mark demonstration.
Physical sites within a chart and neighboring charts are correlated.
Independent adoption, time saved by annotators, and legible ink remain unmeasured.

The labeled CT data come from EduceLab-Scrolls, © EduceLab / University of Kentucky, and the Vesuvius Challenge.
The Vesuvius Challenge documents the manual sheet IDs and the 3D U-Net prediction masks separately. [Annotation description](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/README.txt)

Parsons, S., Parker, C. S., Chapman, C., Hayashida, M., and Seales, W. B. (2023), *EduceLab-Scrolls: Verifiable Recovery of Text from Herculaneum Papyri using X-ray CT*. [Dataset paper](https://doi.org/10.48550/arXiv.2304.02084)

The source package retrieves scans from their original servers.
The generated CT views and mesh are kept in the local evidence packet. [Data terms](https://dl.ash2txt.org/LICENSE.txt)
