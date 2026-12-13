# Spatial tracing from four marks

Spatial tracing grows a candidate papyrus surface from four ordered marks in an 8-bit CT scan.
It exports native XYZ coordinates as a VC3D TIFXYZ directory.
The v5 network starts from the frozen v4 weights and combines neighboring transverse feature planes at four resolutions along the guide.
A second link head learns which nearby depths belong to the target in adjacent columns.
Prediction uses CT and the four marks.

## Run the tracer

```sh
python -m pip install -r requirements-spatial.txt
python surface_spatial.py SCAN.zarr vc3d-points.json outputs/spatial-mesh
python surface_spatial_demo.py
```

For a local NumPy crop, pass its original XYZ origin with `--origin X Y Z`.
The interactive demo writes `private-preview/review.html`, the TIFXYZ mesh and `example.json` in a new directory.
Use `--output PATH` to choose another directory and `--offline --cache PATH` to require cached inputs.
The separate `python surface_spatial_example.py outputs/spatial-example` command generates the original geometry comparison and local CT plates.
Keep the scan-derived demonstration private.
See the [VC3D import instructions](surface-growth.md#rebuild-the-example).

## Inside the demo

The overview comes from axial plane 761 at pyramid level 4 of the PHercParis4 2.4 µm scan, volume `20260411134726`.
The guide projects into this plane, which samples 38.4 µm per pixel.
The lens enlarges that same scan threefold.
The builder fetches just the relevant bytes of 128³ tiles where supported, fills absent Zarr tiles with zero and checks the complete plane against a pinned SHA-256 before caching it.
A fixed intensity window maps CT values to a warm grayscale.
The **Native patch** link opens the full-resolution mesh, where the spacing is 2.4 µm per voxel.

The replay shows two separate labeled development traces from a 7.91 µm scan.
These illustrate a gain and a loss and are separate from both the native example and the independent test.
Each film frame spans 73 by 49 samples around its original normal ray grid.
This adds context around the original 49-voxel tracing width.
The rings and running totals come from scoring the original vertices before the display coordinates are rounded.
Space toggles playback when the replay panel has focus.
The left and right arrow keys step by section.
The [prize entry](progress-prize-entry.md#verify-a-real-example) gives the selection rule and measured counts.

The results chart reads the frozen, checksum-verified aggregate report.
Select **Accuracy** or **Wrong sheet** and a region to compare its rates with the pooled result.
The browser requires no server, external fonts or live requests.
The embedded [DM Sans](https://fonts.google.com/specimen/DM+Sans) and [Newsreader](https://fonts.google.com/specimen/Newsreader) fonts ship with their [DM Sans](../viewer/type/dmsans-OFL.txt) and [Newsreader](../viewer/type/newsreader-OFL.txt) licenses.

## Fitting and evaluation

We kept the original 31 v4 fitting cubes and added a shifted grid of four-click training charts inside those cubes.
This varies the training guide locations without adding previously scored validation labels to fitting.
The model learns dense target, foreign and background probabilities, with auxiliary supervision for links between rows and between columns.
Training reflects the transverse, depth and guide axes and varies CT contrast.
The training sampler gives extra coverage to fitting charts at 10192.
The 20 previous cubes and the 16 former v4 test cubes were used for checkpoint and decoder validation only.
Both panels have hard 10192 subsets, with 9 and 8 cubes respectively.

The decoder tests contact penalties, support for nearby target peaks and continuity across neighboring rays.
It can use bounded transverse paths and reselect peaks close to their neighbors.
The released network averages two parts of the first spatial checkpoint and one part of the second.
It combines evidence from the original, depth-reflected and column-reflected CT features before choosing depths.
The decoder uses log target probability and raises the contact penalty where the network predicts nearby foreign material.
It reselects a nearby candidate at isolated jumps beyond six voxels from the neighborhood median.
Subvoxel interpolation stays inside a selected peak.
The four marks remain fixed.

The final panel includes **all 13 remaining disjoint cubes** from the frozen v4 inventory.
Each starts at Z 10192, so the test samples a single longitudinal band of Scroll 1.
Their Y origins range from 3792 to 4560 and their X origins range from 2512 to 4560.
We excluded all 67 previously used boxes and all overlaps.
The [inventory and input hashes](surface-spatial-inputs.json) record the selection before label decoding.
The [freeze record](surface-spatial-lock.json) pins the chosen model, settings and implementation before the independent evaluation.

All methods use identical four simulated marks, two-voxel steps and normal rays.
A ray outside the seed row is eligible if the intended sheet occurs within 24 voxels of the starting grid.
A prediction is scored at its nearest voxel.
A different nonzero ID is a contact.
Blanks and unlabeled points count as misses and remain in the denominator.
The accuracy and contact goals use strict comparisons on unrounded pooled counts.
The [v3 results](surface-ridge.md) and [v4 results](surface-context.md) remain available with their original locks.

## Results

### Validation, including the hard 10192 subsets

The previous and former test panels were used for v5 model and decoder selection.
All previously scored controls retain their exact denominators.

| Validation group | Eligible | v4 target | v4 contacts | v5 target | v5 contacts | v5 goals |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Previous 20 | 847,067 | 802,025 (94.683%) | 4,802 (0.567%) | 814,683 (96.177%) | 5,385 (0.636%) | met both strict goals |
| Previous 10192 (9 cubes) | 395,270 | 366,346 (92.682%) | 2,926 (0.740%) | 373,635 (94.527%) | 3,225 (0.816%) | met the accuracy goal |
| Former v4 test 16 | 769,996 | 716,652 (93.072%) | 4,706 (0.611%) | 729,101 (94.689%) | 4,926 (0.640%) | met both strict goals |
| Former test 10192 (8 cubes) | 421,981 | 386,536 (91.600%) | 2,513 (0.596%) | 394,541 (93.497%) | 2,522 (0.598%) | met the contact goal |

Model selection used 5 completed validation comparisons.
The ranking used the smallest margin across the four validation groups and preferred improved native geometry.
The released model uses 3 aligned probability views at inference.

### Independent test on all 13 remaining cubes

The fixed panel used 831 traces on the single 10192 band.
v5 hit 541,283 of 569,337 eligible points (95.073%) with 1,830 other-sheet contacts (0.321%).
On this panel, v5 met both strict goals.
Compared with v4 context on the same points, v5 had 8,623 more target hits and 423 more wrong-sheet contacts.

| Method | Target hits | Other-sheet contacts | Unlabeled | Blank | Traces with contacts |
| --- | ---: | ---: | ---: | ---: | ---: |
| Profile | 478,695 (84.079%) | 2,602 (0.457%) | 88,040 | 0 | 103 |
| Optical flow | 456,892 (80.250%) | 1,620 (0.285%) | 110,825 | 0 | 94 |
| Center | 529,997 (93.090%) | 4,903 (0.861%) | 34,437 | 0 | 151 |
| Cautious | 488,171 (85.744%) | 2,381 (0.418%) | 21,906 | 56,879 | 113 |
| v3 ridge | 529,917 (93.076%) | 4,088 (0.718%) | 35,332 | 0 | 152 |
| v4 context | 532,660 (93.558%) | 1,407 (0.247%) | 35,270 | 0 | 71 |
| v5 spatial | 541,283 (95.073%) | 1,830 (0.321%) | 26,224 | 0 | 71 |

The highest v5 contact rate was in `10192_03792_02768` with 450 contacts in 39,578 eligible points.
The lowest v5 target rate was 88.306% in `10192_03792_03536` with 51,758 hits in 58,612 eligible points.
Exact pooled and per-region counts are available in the [validation report](surface-spatial-validation.json) and [independent report](surface-spatial-fresh.json).

![Target accuracy and wrong-sheet contacts by method and panel](surface-spatial-results.svg)

### Full-resolution mesh geometry

The native example exports 1,225 vertices in the original CT coordinate system.
The table measures absolute normal-offset changes over adjacent vertices on the same guide.

| Method | 95th percentile (voxels) | Largest jump (voxels) |
| --- | ---: | ---: |
| Profile | 0.57 | 1.66 |
| Center | 1.18 | 2.94 |
| v4 context | 12.13 | 43.82 |
| v5 spatial | 8.03 | 35.51 |

The [training and selection record](surface-spatial-training.json) identifies the released checkpoint, decoder and validation ranking.
The evidence archive preserves the tested tradeoffs and the unchanged v3 and v4 independent results.

## Reproduce it

```sh
python -m pip install -r requirements-spatial.txt
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python surface_context_data.py
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python surface_spatial_data.py fitting
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python surface_spatial_data.py validation
OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1 python surface_spatial_train.py --output outputs/spatial-checkpoints --epochs 2
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 python surface_spatial_train.py --output outputs/spatial-hard-focus --epochs 1 --threads 2 --warm-start outputs/spatial-checkpoints/epoch-02.npz --hard-focus
python surface_spatial_train.py --output outputs/spatial-early-average --average outputs/spatial-checkpoints/epoch-01.npz outputs/spatial-checkpoints/epoch-01.npz outputs/spatial-checkpoints/epoch-02.npz
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python surface_spatial_benchmark.py validation --output outputs/spatial-validation.json
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python surface_spatial_benchmark.py fresh --output outputs/spatial-fresh.json
```

Use `--offline` after caching the official inputs.
The repository keeps locked source files, requirements and JSON reports in LF format on every platform because the verification step hashes their exact bytes.
The validation cache is separate from fitting and retains the original double-precision geometry for exact scoring.
The published model ships with its training and selection record.
The native example measures surface geometry on one unlabeled guide.
The benchmark measures label membership, and writing-face accuracy, readable ink and tracer time remain unmeasured.

The labeled data come from EduceLab-Scrolls, © EduceLab / University of Kentucky, via the Vesuvius Challenge.
See the [annotation description](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/README.txt) and [data terms](https://dl.ash2txt.org/LICENSE.txt).
