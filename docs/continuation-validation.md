# Small crossings with CT ridge continuation

On two previously untouched cubes, the texture detector and the continuation candidate each caught 0 of 109 zero- and one-pixel crossings.
Continuation reduced total false alarms from 869 to 851 across 105,826 labeled same-sheet steps.
It remains an experimental evaluator option.

## Why the texture detector missed 118 crossings

Replaying the frozen tracker and model reproduced every published C and D confusion count.
At zero or one pixel of vertical motion there is no interior row for the gap detector to sample, so the texture cutoff decides every small-step alert.
The median texture score on true small crossings fell from 50.70 on B to 3.03 on C and 1.39 on D, against a cutoff of 63.
The highest-scoring same-sheet steps still outranked almost every crossing on C and D.

| Region | Small crossings | Median crossing score | Median same-sheet score | Catches / false alarms at 63 | Catches / false alarms at 20 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development B | 89 | 50.70 | 0.49 | 35 / 202 | 76 / 1,538 |
| C | 26 | 3.03 | 0.34 | 0 / 37 | 3 / 874 |
| D | 93 | 1.39 | 0.09 | 1 / 46 | 12 / 563 |

The original fit sampled odd sections in B and selected its cutoff on nearby even sections of that same cube.
To test how much this mattered, two new fits used identical tree settings, the same original-cube samples, and equally many crossing and same-sheet examples from either A or B.
Each fit used 156,180 pairs, including 30,740 crossings.
The table compares their rankings on the same tracker steps at the original detector's small-step false-alarm count for each evaluation cube.
These matched cutoffs use development labels for diagnosis.

| Evaluation | False alarms held fixed | Trained on original + A | Trained on original + B |
| --- | ---: | ---: | ---: |
| A | 237 | 58/65 caught | 8/65 caught |
| B | 202 | 4/89 caught | 37/89 caught |

The advantage follows the region included in training even at equal false alarms.
This explains why B gave an optimistic estimate of transfer.
The experiment cannot identify which individual texture cues the trees relied on.

## Frozen test protocol

Regions C and D are development data for this experiment.
Regions E (`00768_02152_03536`) and F (`09168_02512_02768`) were selected from the public directory by location before inspecting their CT or labels.
Their 256-voxel extents are disjoint from all five development cubes and each other along the first source coordinate.

The candidate keeps the 10% CT gap rule for moves of at least two pixels.
For a zero- or one-pixel move it alerts at a texture score of 75 or higher, or at a score of at least 25 when the CT ridges separate across sections with a trough of at least 55%.
Cutoff selection used the five development cubes, with each cube's original small-step false-alarm count as the ceiling.
The rule and cutoffs were frozen before downloading E or F.
The frozen `continuation.py` has SHA-256 `427b9618b65cb54b952edf9b728851304f3cadecb40692883744aa0b61492a81` with LF line endings.
The learned texture weights are identical to the original detector.
Both endpoints are tracked forward and backward in section at their respective columns using the original brightness tracker.
At separations of at least three rows, the probe compares the dimmer ridge endpoint with the darkest two-column mean at the quarter, half and three-quarter positions between them, rounded down to whole rows.
Closer tracks and black endpoints contribute zero.
The support score is the largest median over complete bands at distances 1-3, 4-6, 7-12 and 13-24 in either direction.

The two detectors use identical tracks, four warmup moves, duplicate exclusion, nonzero endpoint labels and exact-column scoring on the original sampling grid.
The acceptance criterion is more small crossings caught on E and F together with no increase in total false alarms versus the frozen texture detector.
The holdout labels are used only to score the frozen predictions.

E uses full-range unsigned 16-bit CT, so both detectors receive its high byte (`value // 256`).
F stores its native 8-bit CT under the NRRD type name `unsigned char`.
Both masks retain their original 16-bit IDs.
The four source files are pinned by SHA-256 in `scan_data.py`. [E source](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/00768_02152_03536/) · [F source](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/09168_02512_02768/)

## Fresh results

| Region | Detector | 0 px caught | 1 px caught | All crossings caught | Small-step false alarms | All false alarms / same-sheet steps |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| E | Gap + texture | 0/14 | 0/9 | 123/173 | 49 | 458/55,340 |
| E | Continuation | 0/14 | 0/9 | 123/173 | 33 | 442/55,340 |
| F | Gap + texture | 0/53 | 0/33 | 73/202 | 29 | 411/50,486 |
| F | Continuation | 0/53 | 0/33 | 73/202 | 27 | 409/50,486 |
| E + F | Gap alone | 0/67 | 0/42 | 196/375 | 0 | 791/105,826 |
| E + F | Gap + texture | 0/67 | 0/42 | 196/375 | 78 | 869/105,826 |
| E + F | Continuation | 0/67 | 0/42 | 196/375 | 60 | 851/105,826 |

On C and D the candidate rescued two small crossings and lost the original detector's one catch, yielding 2/119 with 59 small-step false alarms.
On E and F, 98 of 109 small crossings scored below the minimum texture score of 25.
The remaining four in E and seven in F reached the ridge check and fell below its 55% trough cutoff.
It suppressed 50 existing false alarms and introduced 32 others.
The overall false-alarm rate fell from 0.82% to 0.80%, but the candidate failed the preselected recall criterion.
The larger moves still use the gap rule and account for all 196 fresh catches.
Both fresh regions are from the same scroll and nearby transitions are correlated. [Full comparison](continuation-results.json)
The follow-up runs the ridge check on the skipped crossings and same-sheet steps, then tests a fixed cutoff on another cube. [Ridge audit](ridge-audit.md)

## Reproduce

```sh
python evaluate.py --continuation --output continuation-results.json
```

Add `--offline` to use the verified cache.
The evaluation and both detectors use only the Python standard library.
To repeat the equal-sized A/B training comparison, install the [original refit dependencies](texture-validation.md#reproduce) and run `python diagnose_texture.py --offline`.
