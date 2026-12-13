# Guide-conditioned ridge tracing

Use ridge mode to follow one visible layer of papyrus from four marks in a CT volume.
It writes the same VC3D TIFXYZ format as the earlier profile and center modes.
A sheet hit means the output vertex landed in the intended manual sheet volume.
Writing-face accuracy and ink legibility remain unmeasured.

## Use the tracker

```sh
python -m pip install -r requirements-ridge.txt
python surface_example.py outputs/ridge-example --mode ridge
python surface_grow.py SCAN.zarr vc3d-points.json outputs/ridge-mesh --mode ridge --review
```

The example downloads eight checksummed chunks from the official 2.4-micron Scroll 1 volume.
It saves a VC3D mesh, a CT inspection image, a sampled TIFF and the four native XYZ guide marks.
The example is from a previously mapped area and has no independent manual sheet labels.
The optional offline review shows the ridge result alongside the historical CT methods.
Use a fresh output directory and place the marks in order inside the visible sheet.
The benchmark uses a 24-voxel half-width and two-voxel step.
The demonstration uses a 48-voxel half-width and produces 2,401 vertices.
The example and the standard CLI exported identical full-volume XYZ coordinates from the same crop.
On this example the 95th percentile change in normal offset between neighboring vertices was 5.10 voxels for ridge and 1.08 voxels for center.
The largest changes were 20.49 and 3.17 voxels, respectively.
Check these jumps in the viewer before using the mesh to sample the writing surface.
See the [VC3D import instructions](surface-growth.md#rebuild-the-example).

## How it works

The original profile tracer supplies the working grid, normal and fixed guide row.
Ridge mode samples a CT slab on the normal rays.
It uses the earlier profile, center and optical-flow estimates as proposals.
A second pair of trajectories rewards bright material between darker flanks and finds smooth paths from the guide.
The proposals can disagree when the CT contains two nearby bright layers.
A small gradient-boosted model scores individual candidate depths using local CT intensity, dark flanks, guide contrast and agreement with those trajectories.
The model estimates three outcomes for each depth, covering the intended sheet, another sheet and unlabeled space.
The final choice maximizes the target probability minus seven times the other-sheet probability on each normal ray.
A Gaussian filter with a standard deviation of 0.55 grid cells smooths the selected offsets across the surface.
The guide row stays fixed.
Ridge mode leaves a point blank if the CT provides no support at the predicted position.
At prediction time the inputs are the CT and ordered marks.
Prediction features come from CT intensities and the geometry of the guide and candidate tracks.

## Training and panels

The model was fitted on the 15 regions used before the [20-region study](surface-validation.md).
The four-click protocol sampled training candidates on each region with a fixed seed derived from the region name.
The training code maps manual IDs to three outcome classes and stores no IDs or CT arrays in the model file.
The 15 training cubes are spatially disjoint from the previous 20 and the fresh 16.
The previous 20 served for method development and parameter selection.
They provide a paired comparison to the earlier report.
The fresh panel supplies the independent test.

Before any fresh labels were decoded, we made a geographic inventory of the public harmonized directory.
We excluded all 35 prior 256-voxel boxes and any candidate whose box intersected one.
We first selected one origin per remaining longitudinal coordinate in ascending order.
We then filled the panel to 16 by maximizing the minimum distance to the prior and selected origins, with lexicographic ties.
Each selection also rejected any overlap with already selected boxes.
The [input manifest](surface-ridge-inputs.json) records the geographic inventory used for selection, selected origins and exact file hashes.
The [freeze record](surface-ridge-lock.json) pins the model, code, parameters and protocol that were used for fresh scoring.

Every method receives the same simulated marks from all six axis orders.
Every method is scored at the same normal rays outside the seed row.
A ray is eligible if the intended ID occurs within 24 voxels along it.
We score the nearest voxel at each predicted point.
A foreign nonzero ID is an other-sheet contact.
Unlabeled and blank vertices count as misses and remain in the denominator.
Each panel uses exact pooled integers to test accuracy above 94% and contacts below 0.71%.

## Results

### Previous 20 regions

All methods used 1,248 traces, with 847,067 eligible points out of 867,024 attempted points.
Ridge tracing met the accuracy goal and missed the contact goal on this panel.
Compared with center on the previous 20 regions, ridge had 2,815 more target hits and 3,483 fewer other-sheet contacts.
Relative to center, ridge improved target hits in 14 of 20 regions and reduced contacts in 16 of them.
The highest ridge contact rate was in cube `01744_02512_03024`, with 1,680 of 44,194 eligible points (3.801%).
The largest target loss against center was 358 points in cube `10192_03792_02512`.

| Method | Target hits | Target rate | Other sheet | Contact rate | Unlabeled | Blank | Traces touching other sheets |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Profile | 740,282 | 87.394% | 6,010 | 0.710% | 100,775 | 0 | 243 |
| Optical flow | 717,742 | 84.733% | 5,145 | 0.607% | 124,180 | 0 | 211 |
| Center | 796,548 | 94.036% | 14,354 | 1.695% | 36,165 | 0 | 353 |
| Cautious | 737,653 | 87.083% | 7,023 | 0.829% | 19,891 | 82,500 | 283 |
| Ridge | 799,363 | 94.368% | 10,871 | 1.283% | 36,833 | 0 | 320 |

### Fresh 16 regions

All methods used 1,072 traces, with 731,763 eligible points out of 745,416 attempted points.
Ridge tracing missed both strict goals on this panel.
Compared with center on the fresh 16 regions, ridge had 577 fewer target hits and 1,650 fewer other-sheet contacts.
Relative to center, ridge improved target hits in 9 of 16 regions and reduced contacts in 14 of them.
The highest ridge contact rate was in cube `10192_04304_02512`, with 1,367 of 53,416 eligible points (2.559%).
The largest target loss against center was 619 points in cube `01744_02256_03792`.

| Method | Target hits | Target rate | Other sheet | Contact rate | Unlabeled | Blank | Traces touching other sheets |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Profile | 622,563 | 85.077% | 4,329 | 0.592% | 104,871 | 0 | 167 |
| Optical flow | 594,756 | 81.277% | 3,672 | 0.502% | 133,335 | 0 | 146 |
| Center | 681,742 | 93.164% | 8,350 | 1.141% | 41,671 | 0 | 247 |
| Cautious | 632,227 | 86.398% | 5,028 | 0.687% | 24,631 | 69,877 | 182 |
| Ridge | 681,165 | 93.085% | 6,700 | 0.916% | 43,898 | 0 | 223 |

The rates shown are rounded after calculation.
Each goal uses strict integer comparisons with the full eligible count.
The [previous-panel report](surface-ridge-previous.json) and [fresh-panel report](surface-ridge-fresh.json) list exact regional counts for all methods.

![Regional target and contact rates for center and ridge tracing](surface-ridge-regions.svg)

### Development tradeoffs

The frozen configuration had the lowest contact count among the variants that exceeded 94% target accuracy on the previous panel.
The calibration sweeps and their regional counts are in the separate aggregate evidence package.
Parameter selection used the previous panel and fitting used the earlier 15 regions.

| Development family | Configurations | Highest target count | Lowest contact count |
| --- | ---: | ---: | ---: |
| CT ridge, centroid and optical flow variants | 8 | 801,405 (94.609%) | 8,240 (0.973%) |
| Learned contact weights and path variants | 17 | 804,898 (95.022%) | 9,341 (1.103%) |
| Two continuously tracked CT valleys | 12 | 795,369 (93.897%) | 10,868 (1.283%) |
| Additional trajectory and risk smoothing | 15 | 794,937 (93.846%) | 7,792 (0.920%) |
| Learned corrections to a high-coverage trace | 18 | 803,074 (94.806%) | 11,826 (1.396%) |

The extrema in a row can come from different configurations.

## Reproduce the measurements

```sh
python -m pip install -r requirements-ridge.txt
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python surface_ridge_benchmark.py previous --output outputs/ridge-previous.json
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python surface_ridge_benchmark.py fresh --output outputs/ridge-fresh.json
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=4 python surface_ridge_train.py outputs/refitted-model.txt --jobs 4
```

The benchmarks retrieve hash-pinned files from the official server, or use verified copies in `.scan-cache`.
Add `--offline` when the inputs are already cached.
The training command retrieves any of its 15 required pairs missing from that cache.
It writes to the explicitly supplied path without replacing the locked model.
Refitting in the recorded Cloud environment reproduced the locked model byte for byte.
The two reports provide pooled and per-region counts.
Nearby guides can revisit the same material, so the eligible points are correlated.
The study covers one scroll and simulated marks.

The labeled data come from EduceLab-Scrolls, © EduceLab / University of Kentucky, via the Vesuvius Challenge.
The source and aggregate reports omit CT imagery and manual IDs.
See the [annotation notes](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/README.txt) and [data terms](https://dl.ash2txt.org/LICENSE.txt).
