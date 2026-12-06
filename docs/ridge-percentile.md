# Regional ridge percentiles

This experiment asks whether a fixed percentile of each cube's CT ridge scores can recover small sheet crossings at the previous false-alarm rate.

## Calibration on E and F

The earlier 76.54% absolute ridge cutoff spent the E/F budget but left 16 of 22 allowed false alarms unused on G.
A known one-pixel crossing on G scored 75.28%.
G therefore serves as a check on that specific crossing, and H tests generalization. [Earlier ridge audit](ridge-audit.md)

Each cube contributes one ridge score per distinct post-warmup zero- or one-pixel step on the original grid.
The reference distribution includes every such CT step, including steps with an unlabeled endpoint.
For a given score, its rank counts all scores at least that high in the same cube.
At an upper-tail fraction of `q` parts per million, the rule admits a step when its rank times 1,000,000 is at most `q` times the number of CT steps.
All steps tied at the boundary receive the same decision.
Only steps with two nonzero manual sheet IDs count toward catches and false alarms.
Larger moves use the existing 10% gap test.

E and F supply the only calibration labels.
The fit selects the largest integer `q` that flags at most 60 of their pooled 98,932 labeled same-sheet small steps.
Crossing recall plays no role in choosing `q`.
On G and H, the frozen `q` sets a raw cutoff using only that cube's CT score distribution.

The frozen setting is **619 parts per million**, a percentile cutoff of **99.9381**.
The next setting, 620, produced 61 false alarms.

| Calibration region | Distinct small CT steps | Local ridge cutoff | Small crossings caught | Small false alarms / labeled same-sheet steps |
| --- | ---: | ---: | ---: | ---: |
| E | 55,517 | 77.4208% | 1/23 | 30/51,320 |
| F | 58,122 | 75.7885% | 0/86 | 30/47,612 |

The calibration file was frozen before scoring G with the new rule or downloading H.
Its SHA-256 with LF line endings is `48a5d4fba6630fd2f74623519bd0dd721dc118386392ac29cc099b37c1f42f77`. [Frozen calibration](ridge-percentile-calibration.json)

## Validation protocol

The primary false-alarm ceiling for each region is its labeled same-sheet small-step count times 60/98,932, rounded down.
The previous continuation rule's actual false-alarm count on those same steps supplies the second ceiling.
The preselected success condition requires more small crossings caught than continuation and false alarms within both ceilings.
The absolute 76.54% baseline is also scored on the same edges.

H is `01024_02152_04048`.
Its source ID was selected before fetching the data, by maximizing the minimum distance along the first source coordinate from the eight previously used cube starts and breaking ties by lexicographic cube ID.
The closest previous start is 256 voxels away, equal to a full cube width. [Scroll 1 cube index](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/)
H's CT uses little-endian 16-bit voxels under the NRRD spelling `unsigned short`.
The loader takes the high byte for tracking, as on E, and retains the full 16-bit IDs in the mask. [Region H source files](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/01024_02152_04048/)
H's CT header gives the global origin as `(4048, 2152, 1024)` and its mask header gives `(1024, 2152, 4048)`.
The analysis pairs the published arrays by cube-local storage index, consistent with the earlier cubes and the source's description of the matching files. [Annotation format](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/README.txt)
A registration check sampled the interior from index 12 through 243, every seven sections, five rows and five columns.
The 25,575 labeled samples averaged 166.90 in the 8-bit CT at their stored positions, 122.35 ten rows away averaged over both directions, and 121.08 with section and column swapped.

## Known crossing on G

At section 20, column 89, the tracker moved from row 72 on sheet 18 to row 73 on sheet 19.
Its ridge score of 75.2822% ranked 15th among 56,097 CT steps, within the quota of 34.
G's local cutoff was 72.6934%.
The candidate caught this crossing and missed the other 52.

Of the 34 alerts, one was a labeled crossing, 25 were labeled same-sheet steps and eight had an unlabeled endpoint.
That exceeded the 22-alarm rate ceiling by three while staying below the previous continuation rule's 90 false alarms.
The absolute 76.54% rule caught none and produced six small-step false alarms. [Known-jump report](ridge-percentile-g.json)

## Fresh region H

| Rule on H | 0 px caught | 1 px caught | Small false alarms | All crossings caught | All false alarms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Previous continuation | 0/35 | 1/24 | 34 | 99/188 | 595 |
| Absolute ridge at 76.54% | 0/35 | 0/24 | 25 | 98/188 | 586 |
| Frozen regional percentile | 0/35 | 0/24 | 35 | 98/188 | 596 |

H's 57,968 distinct small CT steps gave a quota of 35 and a local ridge cutoff of 74.5724%.
All 35 alerts landed on labeled same-sheet steps, although 21,839 small steps in H had an unlabeled endpoint.
With 36,070 labeled same-sheet small steps, the E/F rate allowed 21 false alarms.
The percentile exceeded that ceiling by 14 and missed all 59 small crossings, including the one caught by continuation.
The absolute ridge rule also exceeded the ceiling, by four. [Fresh H report](ridge-percentile-h.json)

The percentile fixes how many CT steps can alert in each region.
The share of those alerts landing on labeled same-sheet steps varied from 25/34 on G to 35/35 on H.
The [follow-up audit](flank-validation.md) ranks all 59 H crossings, compares them to the 35 false alarms and tests a CT flank criterion on fresh region I.

## Reproduce

```sh
python ridge_percentile.py calibrate --offline --output docs/ridge-percentile-calibration.json
python ridge_percentile.py g --offline --output docs/ridge-percentile-g.json
python ridge_percentile.py holdout --offline --output docs/ridge-percentile-h.json
```

Omit `--offline` to fetch any missing pinned source files.
The two checks record the SHA-256 of the same calibration file normalized to LF line endings.
