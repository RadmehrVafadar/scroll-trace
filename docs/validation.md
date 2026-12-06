# Original CT gap validation on separate scroll regions

This records the comparison made before texture fitting.
A and B were later used for development of the small-step model. [Fresh tests C and D](texture-validation.md)

Across 85,220 scored steps, CT gap contrast cut false alarms by 74.2% and caught 30 fewer true crossings.

| Region | Detector | Caught | Missed | False alarms | True negatives | Precision | Recall |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Test A | Step size | 197 | 94 | 870 | 51,619 | 18.5% | 67.7% |
| Test A | CT gap | 180 | 111 | 450 | 52,039 | 28.6% | 61.9% |
| Test B | Step size | 15 | 104 | 1,287 | 31,034 | 1.2% | 12.6% |
| Test B | CT gap | 2 | 117 | 106 | 32,215 | 1.9% | 1.7% |
| Combined | Step size | 212 | 198 | 2,157 | 82,653 | 8.9% | 51.7% |
| Combined | CT gap | 182 | 228 | 556 | 84,254 | 24.7% | 44.4% |

On the same 410 crossings, the new rule rescued five the original missed and lost 35 that the original caught.
It removed 1,623 original false alarms and introduced 22.
Test B contained 89 crossings with a vertical move of zero or one pixel out of 119 total.
These moves leave no interior row to probe, which forces the CT gap score to zero.
Neighboring steps are correlated and both test cubes come from the same scroll.
The figures describe this sampling grid and its directly labeled transitions.

## Protocol fixed before scoring

The original cube, `01744_02256_04048`, was used to develop the gap score and choose the 10% cutoff.
The comparison uses the original 6-pixel displacement alarm and the same brightness tracker for both detectors.
The two test cubes were selected by location before examining their CT values or mask labels.
Their 256-voxel extents are disjoint from the development cube and from each other along the first coordinate of the source identifiers.

| Split | Scroll 1 cube |
| --- | --- |
| Development | `01744_02256_04048` |
| Test A | `07376_03024_04048` |
| Test B | `10192_03792_03792` |

Each test cube uses sections 4, 12, 20 and so on through 252.
Each section has four 64-column windows beginning at 0, 64, 128 and 192, with 16 seed rows from 8 to 248 at intervals of 16.
The first four moves in each trace are discarded so a seed placed in empty space has a chance to settle.
Converged traces contribute each identical directed step only once per section and column.
Every remaining step whose two endpoints have nonzero manual sheet IDs is scored.
A change of ID between consecutive points is a crossing, including a change at zero vertical displacement.
Each detector receives identical steps, and neither alarm reads the mask.

Each CT gap probe measures the relative intensity dip between the two tracker rows.
The score is the highest median across eight directions in the column/section plane, using offsets 8, 12, 16, 20 and 24.
Only directions with five in-bounds probes contribute.
The detectors, cutoffs, grid, exclusions and matching rule were fixed before running either test cube.

There were 4,096 seeded traces, 119,846 repeated steps after the warmup, and 36,598 distinct steps with an unlabeled endpoint.
The latter two groups are excluded from both detectors' denominators.
Crossings separated by an unlabeled interval are outside this scoring definition.

## Reproduce the comparison

```sh
python evaluate.py --output test-results.json
```

Use `--offline` to read the verified NRRDs from the local cache.
The current evaluator also scores texture and regions C and D.
The original A and B confusion matrices, paired changes, crossing counts and coordinates are preserved in the historical report. [Recorded JSON](validation-results.json)

The source directories contain the CT and manual labels for the two held-out cubes. [Test A](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/07376_03024_04048/) · [Test B](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/10192_03792_03792/)
