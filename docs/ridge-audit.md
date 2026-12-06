# Ridge checks without the texture cutoff

The 55% ridge check recovered four of the 98 crossings skipped in E and F.
Matching the prior false-alarm budget retained one, and the frozen 76.54% cutoff caught 0/53 on fresh region G.

## Audit and false-alarm budget

The preceding continuation detector skipped the ridge check on 98 of the 109 labeled small crossings in E and F because their texture scores were below 25.
This audit measures the original CT trough on every distinct zero- or one-pixel step after warmup, including steps with an unlabeled endpoint.
Only steps with two nonzero sheet IDs enter the confusion counts.
The tracker, grid, duplicate exclusion, exact-column matching and 10% gap rule on larger moves are shared with the [previous experiment](continuation-validation.md).

The diagnostic cutoff is the original 55% trough.
The audit records both a pure ridge decision and the effect of removing only the texture floor, which retains the prior automatic alert for texture scores of 75 or higher.
The candidate for fresh testing uses only the trough on small steps.

E and F are now calibration regions.
The budget is the previous continuation rule's pooled 60 small-step false alarms among 98,932 labeled same-sheet small steps.
The 791 false alarms from larger moves bring the corresponding total budget to 851.
The frozen threshold is the lowest hundredth of a percentage point that fits the small-step budget on these negatives.
Equal scores receive the same decision and a score at the cutoff alerts.
Only labeled same-sheet scores set the cutoff.

## E and F results

The ridge check ran on 113,639 distinct small steps.
Of these, 14,598 had an unlabeled endpoint, leaving 109 crossings and 98,932 same-sheet steps for scoring.

| Region | Ridge checks | Below-25 crossings caught at 55%, 0 px | Below-25 crossings caught at 55%, 1 px | Added false alarms after removing the floor | Frozen ridge catches | Frozen / previous small-step false alarms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| E | 55,517 | 2/12 | 0/7 | 701 | 1/23 | 40 / 33 |
| F | 58,122 | 2/49 | 0/30 | 928 | 0/86 | 20 / 27 |
| E + F | 113,639 | 4/61 | 0/37 | 1,629 | 1/109 | 60 / 60 |

The 55% ridge check caught four of the 98 skipped crossings.
Their troughs were 55.13% and 83.96% in E, and 75.27% and 59.10% in F.
Keeping the old high-texture override and removing the floor raised small-step false alarms from 60 to 1,689.
Using the 55% trough alone produced 1,664 small-step false alarms.

The budget-matched threshold was **76.54%**.
It retained one zero-pixel crossing in E at section 228, column 178, row 7, where the texture score was 2.96.
Both rules produced 851 total false alarms on E/F. [Calibration report](ridge-audit.json)

## Fresh test protocol

Region G is `02256_02000_02000`.
Among the published cube IDs, its first coordinate has the largest minimum distance from the seven previously used first coordinates.
The source IDs broke the tie at that coordinate in lexicographic order.
Its nearest previous cube starts 512 voxels away along that axis, and each cube spans 256 voxels. [Scroll 1 cube index](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/)

The E/F cutoff was frozen before downloading G.
The calibration report at that point had SHA-256 `de3478cd38de0e3b65490ab734bce3e4a118d7cdf1b4725eb338536df53fa10d` with LF line endings.
The test used G's native 8-bit CT and 16-bit sheet labels. [Region G source](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/02256_02000_02000/)
The prospective comparison applies it once on G and reports its observed false alarms against the prior continuation detector on the same steps.
The E/F false-alarm rate also gives a second ceiling on G, rounded down to a whole count using G's number of labeled same-sheet small steps.
An improvement requires more exact small crossings caught on G than the prior continuation rule while meeting both ceilings.
A separate ranking diagnostic counts how many crossings can be reached at the tighter ceiling using the ridge score alone.
It charges every same-sheet step that equals or exceeds a crossing's score, and uses the G labels only to evaluate the ranking.

## Fresh region G

| Detector | 0 px caught | 1 px caught | Small-step false alarms | All crossings caught | All false alarms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gap alone | 0/39 | 0/14 | 0 | 46/154 | 161 |
| Gap + texture | 0/39 | 0/14 | 195 | 46/154 | 356 |
| Previous continuation | 0/39 | 0/14 | 90 | 46/154 | 251 |
| Ridge alone at 55% | 0/39 | 1/14 | 218 | 47/154 | 379 |
| Frozen ridge at 76.54% | 0/39 | 0/14 | 6 | 46/154 | 167 |

All 56,097 distinct small steps received a ridge check, including 18,704 with an unlabeled endpoint.
G had 37,340 labeled same-sheet small steps and 41,322 labeled same-sheet steps in all.
The E/F rate allowed 22 small-step false alarms on G.
The frozen rule met that ceiling and the previous rule's 90-alarm ceiling, but missed the recall criterion.

One crossing ranked within the 22-alarm budget.
At section 20, column 89, the tracker moved from row 72 to 73 and from sheet 18 to 19.
Its texture score was 2.89 and its ridge trough was 75.28%, below the frozen 76.54% cutoff.
The matched-budget ranking counts that crossing, while the prospective comparison records it as a miss.
G is a single additional cube from the same scroll. [Fresh report](ridge-holdout.json)
The [regional percentile experiment](ridge-percentile.md) uses E and F to calibrate a rank cutoff, revisits this G crossing and tests the frozen rule on H.

## Reproduce

```sh
python ridge_audit.py calibrate --offline --output docs/ridge-audit.json
python ridge_audit.py holdout --output ridge-holdout.json
```

The first command reads only E and F.
The second reads the frozen audit and region G, and records the audit file's SHA-256 with LF line endings.
Omit `--offline` on the first run to fetch any missing calibration files, or add it to the holdout run when G is cached.
