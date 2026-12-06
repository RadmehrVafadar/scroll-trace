# Small crossings on two untouched scroll regions

CT texture recovered 35 of 89 zero- and one-pixel crossings on development region B, including the one-pixel move at column 71.
On two untouched regions it recovered 1 of 119 and added 83 false alarms to the gap detector.

| Region | Scored steps | 0 px caught | 1 px caught | All caught, step / gap / gap + texture | False alarms, step / gap / gap + texture |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development A | 52,780 | 25/33 | 30/32 | 197 / 180 / 235 of 291 | 870 / 450 / 687 |
| Development B | 32,440 | 22/68 | 13/21 | 15 / 2 / 37 of 119 | 1,287 / 106 / 308 |
| Fresh C | 62,258 | 0/7 | 0/19 | 139 / 113 / 113 of 178 | 957 / 349 / 386 |
| Fresh D | 51,923 | 0/60 | 1/33 | 247 / 214 / 215 of 386 | 789 / 404 / 450 |
| Fresh C + D | 114,181 | 0/67 | 1/52 | 386 / 327 / 328 of 564 | 1,746 / 753 / 836 |

The two small-step columns show the combined detector.
The older detectors catch zero at both sizes by construction.
On fresh data, 84 additional alerts yielded one correct crossing at its exact labeled column.
Overall false alarms stayed below 1% of labeled same-sheet steps in both fresh regions, at 0.62% in C and 0.87% in D.
The small-crossing improvement seen in B transferred poorly.
The [follow-up experiment](continuation-validation.md) measures the score shift on C and D and tests CT ridge continuation on two further regions.

## How the detector was fitted

All comparisons use the same brightness tracker and published 3D CT.
With a vertical move of zero or one pixel, both sampled points can lie on different sheets even though there is no interior row to inspect.
For these moves a gradient-boosted tree model compares CT brightness on both sides of the step across 3D neighborhoods at five scales.
For moves of two pixels or more, the combined detector uses the original 10% gap cutoff.
The 4-pixel crossing and the 8-pixel same-sheet development control retain their respective decisions.

The fit used 239,325 labeled pairs from odd-numbered sections of the original cube, A and B.
The training sampler includes adjacent labeled voxels and actual tracker steps, with extra sampling of rare crossings.
Prediction receives only CT features and the signed row movement.
The output is a score from 0 to 100, with its scale affected by the training class mix.

The cutoff was selected on B to catch the most small crossings with fewer than 1% false alarms among its 32,321 labeled same-sheet steps.
Ties used the highest integer cutoff with the same catch count, giving 63 and 308 false alarms (0.95%).
A and B were test regions for the earlier gap detector and are development data for the texture model.
Their scored sections are adjacent to training sections in the same volumes.

## Fresh test protocol

Two 256-voxel cubes were reserved by location before fitting.
Their extents are disjoint from all three development cubes and each other along the first coordinate of the source identifiers.
The model weights and cutoff were frozen before either new volume or mask was downloaded. [Region C, `00064_02664_04304`](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/00064_02664_04304/) · [Region D, `08400_04304_03280`](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/08400_04304_03280/)

We reused the original grid of 32 sections, four 64-column windows per section and 16 seed rows per window.
We skipped the first four moves, counted converged directed steps once and scored every remaining pair with two nonzero manual sheet IDs.
Changing IDs at the exact tested column is a crossing, and alerting between identical IDs is a false alarm.
Across C and D, 109,735 repeated steps and 17,748 steps with an unlabeled endpoint were excluded.
Neighboring steps are correlated, and both cubes belong to the same scroll.
The replay highlights events with five consecutive labeled points before and six from the crossing onward.
That display criterion has no effect on the reported counts.

## Reproduce

```sh
python evaluate.py --output texture-results.json
```

After the first download, add `--offline` to use the checksummed cache.
The published report includes all confusion matrices, the small-step strata, exclusions, bookmarks and frozen model digest. [Recorded results](texture-results.json)

The optional refit uses Python 3.12, NumPy 2.3.5 and scikit-learn 1.7.2.
The shipped model is sufficient for the replay, builder and evaluation.

```sh
python -m pip install numpy==2.3.5 scikit-learn==1.7.2 scipy==1.16.3 joblib==1.5.2 threadpoolctl==3.6.0
python fit_texture.py --offline --output refit.json
```

The reference refit reproduced SHA-256 `fb9fdc4f214ee7828b465093604f360a89aa8857d4e6a45eaba5da07fc17cada`.
The fit reads only the three development cubes.
