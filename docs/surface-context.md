# Contextual tracing from four marks

Context mode grows a candidate papyrus surface for VC3D.
It receives an 8-bit CT scan and four ordered marks inside a visible sheet.
It combines a two-dimensional CT network with the same guide, normal and sampling grid as the [earlier evaluations](surface-ridge.md).

## Run context mode

```sh
python -m pip install -r requirements-context.txt
python surface_context.py SCAN.zarr vc3d-points.json outputs/context-mesh
python surface_context_example.py outputs/context-example
```

The first build of the example retrieves eight verified chunks from the official 2.4-micron PHercParis4 scan.
It writes a TIFXYZ mesh in native XYZ, three local CT views and a JSON record of the marks and mesh geometry.
Use a fresh output directory.
For a local NumPy crop, pass its original XYZ origin using the CLI option `--origin X Y Z`.
The example and benchmark use 24 voxels on each side.
The native example uses the 2.4-micron scan and is separate from the labeled evaluation cubes.
The native example contains 1,225 context vertices.
The 95th percentile normal-offset change between adjacent vertices was 12.13 voxels for context and 1.18 for center.
The largest changes were 43.82 and 2.94 voxels, respectively.
The native mesh is a diagnostic example with substantial local jumps.
The sheet-membership benchmark measures label accuracy and contact frequency.
See the [VC3D import instructions](surface-growth.md#rebuild-the-example).

## Method

At the benchmark settings, the network sees a 25 by 69 transverse plane at each column.
The 69 depth samples include 10 voxels of CT padding on either side of the 49 candidate depths.
The inputs include two neighboring CT planes, guide contrast, a seed heatmap and soft maps from the earlier profile, flow and center traces.
A compact network downsamples three times to combine evidence across the plane and restores local detail with skip connections.
The output gives separate probabilities for background, another sheet and the target sheet.
A second head estimates whether each candidate belongs to the same target layer as a depth up to two voxels away in the next row.
Training reflects the transverse and depth axes and varies contrast.
Unlabeled voxels receive less weight because some sheet boundaries have incomplete annotations.

The decoder compares candidate scores and can follow the strongest sequence of learned links from the guide.
The shipped decoder uses the seventh dense checkpoint and averages the probability maps from the original and depth-reflected inputs.
It subtracts 19 times the foreign probability from the target probability.
It smooths this score across columns and candidate depths before choosing a peak.
The selected setting uses the learned links as an auxiliary training signal for the shared network.
Subvoxel interpolation stays within the selected peak.
Rows and depths from the published protocol define the scoring grid.
The four marks remain fixed.
The saved mesh leaves blank vertices where the continuous position lacks CT support.

## Data and protocol

Fitting used the original 15 cubes and all 16 already scored in the v3 experiment.
The previous 20 regions were reserved for model comparison and decoder calibration.
The independent v4 panel contains 16 more geographic boxes and excludes all 51 prior cubes and any overlap.
The [input manifest](surface-context-inputs.json) records the directory inventory, coordinate selection and exact SHA-256 hashes.
The [freeze record](surface-context-lock.json) records the code, model, settings and inputs used before the independent scoring run.
The [v3 benchmark and negative result](surface-ridge.md) remain available with their original lock and result files.

Each comparison uses the same four simulated marks, all six axis orders and a two-voxel step.
The seed row is excluded.
A normal ray is eligible if the intended manual ID occurs somewhere within 24 voxels of the starting grid.
Each prediction is scored at its nearest voxel.
A different nonzero ID is a contact, and a blank or unlabeled voxel is a miss.
The two thresholds are checked strictly on pooled integers across all eligible rays.
Nearby rays can visit the same part of a sheet, and the panels come from one scroll.
Writing-face accuracy and legible ink remain unmeasured.

## Results

### Previous 20 regions

All methods used 1,248 traces and 847,067 eligible points out of 867,024 attempted.
Context tracing met both strict goals.
Compared with Center, context had 5,477 more target hits and 9,552 fewer other-sheet contacts.
Compared with v3 ridge, context had 2,662 more target hits and 6,069 fewer other-sheet contacts.
Context gained target hits in 12 regions and reduced contacts in 18 regions compared with v3 ridge.
The highest context contact rate was in `10192_04560_03792`, with 763 contacts in 49,820 eligible points (1.532%).
The largest context loss against v3 ridge was 1,334 target hits in `10192_03792_02512`.

| Method | Target | Accuracy | Other sheet | Contact rate | Unlabeled | Blank | Traces with contacts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Profile | 740,282 | 87.394% | 6,010 | 0.710% | 100,775 | 0 | 243 |
| Optical flow | 717,742 | 84.733% | 5,145 | 0.607% | 124,180 | 0 | 211 |
| Center | 796,548 | 94.036% | 14,354 | 1.695% | 36,165 | 0 | 353 |
| Cautious | 737,653 | 87.083% | 7,023 | 0.829% | 19,891 | 82,500 | 283 |
| v3 ridge | 799,363 | 94.368% | 10,871 | 1.283% | 36,833 | 0 | 320 |
| v4 context | 802,025 | 94.683% | 4,802 | 0.567% | 40,240 | 0 | 203 |

### Fresh 16 regions

All methods used 1,149 traces and 769,996 eligible points out of 794,664 attempted.
Context tracing met the contact goal and missed the accuracy goal.
Compared with Center, context had 5,491 more target hits and 7,545 fewer other-sheet contacts.
Compared with v3 ridge, context had 4,479 more target hits and 5,565 fewer other-sheet contacts.
Context gained target hits in 12 regions and reduced contacts in 16 regions compared with v3 ridge.
The highest context contact rate was in `10192_03536_03792`, with 1,090 contacts in 53,772 eligible points (2.027%).
The largest context loss against v3 ridge was 473 target hits in `10192_03536_03792`.

| Method | Target | Accuracy | Other sheet | Contact rate | Unlabeled | Blank | Traces with contacts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Profile | 648,322 | 84.198% | 5,845 | 0.759% | 115,829 | 0 | 224 |
| Optical flow | 620,220 | 80.548% | 4,978 | 0.646% | 144,798 | 0 | 188 |
| Center | 711,161 | 92.359% | 12,251 | 1.591% | 46,584 | 0 | 325 |
| Cautious | 657,279 | 85.361% | 6,400 | 0.831% | 27,759 | 78,558 | 243 |
| v3 ridge | 712,173 | 92.490% | 10,271 | 1.334% | 47,552 | 0 | 292 |
| v4 context | 716,652 | 93.072% | 4,706 | 0.611% | 48,638 | 0 | 183 |

The [previous report](surface-context-previous.json) and [fresh report](surface-context-fresh.json) contain exact regional counts.
The historical controls in the previous report reuse the earlier rerun after checking trace counts and denominators by region.
All six methods ran on the newly selected independent cubes.

![Regional accuracy and other-sheet contacts for v3 ridge and v4 context](surface-context-regions.svg)

### Development comparison

All checkpoint and decoder selection used the previous 20 cubes.
We preferred configurations that met both strict goals and then maximized the smaller margin above the accuracy goal or five times below the contact goal, measured in percentage points.
The largest margin came from the epoch 7 with depth reflection validation run.
The separate evidence package includes every development sweep, including the failed or lower-coverage settings.

| Validation run | Tested settings | Settings meeting both | Highest target rate | Lowest contact rate |
| --- | ---: | ---: | ---: | ---: |
| epoch 3 | 52 | 1 | 97.405% | 0.259% |
| epoch 5 with depth reflection | 27 | 2 | 96.208% | 0.654% |
| epoch 6 with depth reflection | 49 | 26 | 95.991% | 0.449% |
| epoch 7 with depth reflection | 49 | 32 | 96.384% | 0.492% |
| two ray fine-tuning epochs with depth reflection | 39 | 0 | 96.660% | 0.661% |

The highest target rate and lowest contact rate can come from different settings.

## Reproduce training and scoring

```sh
python -m pip install -r requirements-context.txt
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python surface_context_data.py
OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1 python surface_context_train.py --output outputs/context-checkpoints --epochs 7 --schedule-epochs 9
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 python surface_context_train.py --output outputs/context-decision --warm-start outputs/context-checkpoints/epoch-06.npz --decision --epochs 2 --columns 10 --threads 2
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python surface_context_benchmark.py previous --output outputs/context-previous.json
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python surface_context_benchmark.py fresh --output outputs/context-fresh.json
```

Build and train steps cache features only from the 31 fitting regions.
The dense run produced seven checkpoints on the planned nine-epoch learning-rate schedule.
The separate ray-loss experiment continued the sixth checkpoint for two more passes on the same fitting regions.
The frozen benchmark uses the shipped weights.
The [training record](surface-context-training.json) identifies the selected checkpoint and records both runs and their peak memory.
The development sweep accepts alternate checkpoints only on the previous panel.
Use `--offline` when the verified inputs are already cached.
The source and aggregate evidence contain no scan images or per-guide evaluation labels.

The labeled data come from EduceLab-Scrolls, © EduceLab / University of Kentucky, via the Vesuvius Challenge.
See the [annotation description](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/README.txt) and [data terms](https://dl.ash2txt.org/LICENSE.txt).
