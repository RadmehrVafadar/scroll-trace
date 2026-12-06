# H crossing ranks and a fresh CT test

The [regional ridge percentile](ridge-percentile.md) missed all 59 small crossings on H.
A rule combining local CT, texture and ridge evidence recovered the continuation catch on H and caught 0/51 small crossings on fresh region I.

## Where H's crossings ranked

Rank 1 is the highest trough among all 57,968 distinct zero- and one-pixel steps, including the 21,839 with an unlabeled endpoint.
The old rule admitted ranks 1 through 35.
The table uses the last rank in each tie, as the frozen rule did.
The [per-edge audit](h-ridge-ranks.csv) gives both ends of every tie, the exact voxel pair and sheet IDs, the texture rank, and the number of labeled same-sheet steps scoring at least as high.

| H group | Count | Best ridge rank | Median ridge rank | Worst ridge rank | Median trough | Median texture |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Missed crossings | 59 | 438 | 20,671 | 57,968 | 0.71% | 4.54 |
| Old ridge false alarms | 35 | 1 | 18 | 35 | 78.63% | 0.35 |

Twenty-eight crossings had zero trough and tied across ranks 21,717 through 57,968.
Only one crossing ranked in the top 1%, and 15 ranked in the top 10%.
The strongest crossing scored 59.77% at section 76, column 146.
A ridge threshold admitting even this first crossing would have flagged 399 labeled same-sheet steps against H's budget of 21.

Continuation caught the one-pixel step at section 204, column 149, from row 207 on sheet 83 to row 206 on sheet 84.
Its trough of 25.18% tied at ranks 3,147–3,148, with 2,584 same-sheet steps scoring at least as high.
Its texture score of 81.23 ranked 11th and triggered continuation's high-texture branch.
All 35 false alarms had texture scores of 9.55 or less, while ten of the 59 crossings scored at least 25.
The highest ridge false alarm scored 84.72% with texture 0.14 on sheet 85 at section 76, column 248.

## What the CT profiles showed

For each endpoint column, the audit measures brightness at the tracked row and four rows to either side, summing the two columns across the current section and its two neighbors.
Local prominence is the percent by which the center exceeds the brighter flank, relative to the center.
Its median was 12.11% at the 59 crossings, 24.20% at the 35 ridge false alarms, and 18.41% across all 36,070 labeled same-sheet steps.
The continuation catch had just 0.27% local prominence.
These distributions overlap.
A competing flank within 5% of center brightness occurred at 12 crossings and four of the 35 false alarms.

## What was frozen

The candidate requires a nonzero center and the brighter of the two flanks to reach at least 95% of the center.
It then alerts on texture ≥81 or ridge trough ≥75%.
At volume borders the profile repeats the nearest voxel.
Moves of two pixels or more retain the 10% gap rule.
All inference inputs come from CT and the tracker coordinates.

E through H are development cubes for this experiment.
On these cubes we compared texture alone, a bounded ridge bonus to texture, and hard or continuous discounts for a clearly isolated center ridge.
The 5% flank gate preserved both known G and H crossings under budget when its two CT signals received separate cutoffs.
Looser 10% and 20% gates lost at least one of those two cases in the same cutoff search.
With the gate fixed, whole-point threshold fitting first maximized the number of development regions with a catch, then total catches, then minimized false alarms.
Remaining ties favored higher texture and then higher ridge cutoffs.
The fit constrained the union of both triggers to 60 false alarms on pooled E/F, 22 on G and 21 on H.

| Development cube | Flank catches | Flank false alarms | Previous percentile catches | Previous percentile false alarms |
| --- | ---: | ---: | ---: | ---: |
| E | 0/23 | 13 | 1/23 | 30 |
| F | 0/86 | 9 | 0/86 | 30 |
| G | 1/53 | 19 | 1/53 | 25 |
| H | 1/59 | 11 | 0/59 | 35 |

On H the candidate removed 31 old false alarms, retained four and introduced seven.
On E it lost the previous percentile's sole catch.
The rule and holdout ID were recorded before downloading I, with LF-normalized SHA-256 `3f3948206050541f96e126761730e213b42b6a2726d13977775ac55a816cf21d`. [Calibration report](flank-calibration.json)

## Fresh region I

Region I is `02000_02000_02000`, selected by maximizing the minimum first-coordinate distance from the nine previous cube starts and breaking ties by source ID.
It shares a face with G and has no overlapping voxels.
The test used the same fixed grid, warmup, directed-edge deduplication and exact-column reference scoring. [Region I source](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/02000_02000_02000/)

| Rule | 0 px caught | 1 px caught | Small false alarms | All crossings caught | All false alarms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Continuation | 0/31 | 0/20 | 19 | 24/128 | 151 |
| Previous ridge percentile | 0/31 | 0/20 | 29 | 24/128 | 161 |
| Frozen flank rule | 0/31 | 0/20 | 15 | 24/128 | 147 |

Of 57,510 small CT steps, 32,456 were labeled same-sheet, 51 were labeled crossings and 25,003 had an unlabeled endpoint.
The E/F rate of 60/98,932 allowed 19 false alarms, also the count from continuation on I.
The candidate met both ceilings and failed the prespecified requirement to catch more small crossings than continuation.
It gained zero and lost zero small crossings against either earlier rule. [Fresh report](flank-holdout.json)

## Reproduce

```sh
python crossing_audit.py calibrate --offline --output docs/flank-calibration.json --h-ranks docs/h-ridge-ranks.csv
python crossing_audit.py holdout --offline --output docs/flank-holdout.json
python inspect_crossing.py --offline --output outputs/h-crossing.html
```

Omit `--offline` to fetch missing pinned cubes.
The HTML shows the H continuation catch and highest ridge false alarm with original CT intensities, independent sheet overlays and both endpoint voxels.
It is generated locally because it embeds source pixels.
The [mesh-review evidence assessment](mesh-review-evidence.md) describes the different ground truth needed to measure reviewer benefit on VC3D surfaces.
