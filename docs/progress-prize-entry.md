# Four marks to a papyrus surface

December 2026 Vesuvius Challenge Progress Prize entry

Tracers need to see where an automatic surface follows the papyrus and where it jumps to a neighboring layer.
Scroll Trace grows a candidate from four marks, links the mesh to the CT sections, and exports full-scan XYZ for VC3D.

On the independent Scroll 1 panel of 831 traces and 569,337 eligible rays, Spatial v5 placed 541,283 points on the target sheet and 1,830 on other sheets.
On identical rays, that is 11,286 more target hits and 3,073 fewer wrong-sheet contacts than Center v2.
Compared with Context v4, v5 gained 8,623 target hits at the cost of 423 additional contacts.

## Verify a real example

Run the [two-command quick start](../README.md#try-spatial-v5-on-scroll-1) and open `private-preview/review.html`.
Drag the lens over the folded layers of Scroll 1.
Select **Play the trace** and watch the dashed amber line touch a neighboring sheet.
White rings count those contacts.
Spatial v5, in mint, makes one wrong-sheet contact on this example.
Pause at section 15 and select **Inspect section** to see that mistake on the 3D surface.
Use **Sheet labels** to check the raw scan underneath.

Select **Failure** for the second example and replay it to see where v5 loses 26 target hits.
Both examples come from the earlier development cube `10192_03024_02256`.
The method uses the first cube by sorted origin in the 10192 band of the earlier 20, then takes the first v5 gain and the first v5 loss in target hits in benchmark guide order.
The replay counts all sections in order.
Selecting a labeled patch directly in the 3D inspector opens the first section with the largest change in the illustrated direction.
The marks were simulated from labels, and the predictor received only the four marks and CT.

| Development trace | Eligible rays | Center v2 hits / contacts | Spatial v5 hits / contacts |
| --- | ---: | ---: | ---: |
| Gain, guide 0 | 667 | 576 / 66 | 605 / 1 |
| Failure, guide 2 | 687 | 674 / 1 | 648 / 0 |

These traces illustrate specific behavior in the viewer.
The panel scores below use every eligible ray in the 13 frozen fresh cubes.

## Independent results

| Method | Target hits | Other-sheet contacts |
| --- | ---: | ---: |
| Center v2 | 529,997 (93.090%) | 4,903 (0.861%) |
| Context v4 | 532,660 (93.558%) | 1,407 (0.247%) |
| Spatial v5 | 541,283 (95.073%) | 1,830 (0.321%) |

Our project goals were strictly above 94% target hits and below 0.71% wrong-sheet contacts on the same eligible rays.
The pooled v5 result met both goals using unrounded counts, as did 9 of 13 cubes individually.
The lowest accuracy was 51,758 / 58,612 (88.31%) in `10192_03792_03536`, which also had 525 contacts (0.896%).
The highest contact rate was 450 / 39,578 (1.137%) in `10192_03792_02768`, with 36,416 target hits (92.01%).

Every method received the same four simulated marks and the same normal rays.
We excluded the seed row, used a 24-voxel half-width and 2-voxel grid step, and scored nearest voxels.
Other nonzero sheet IDs count as contacts, and unlabeled points and blanks count as misses.
The input hashes, model, decoder and scoring were frozen before the fresh labels were opened.
The panel covers all 13 remaining disjoint cubes in the public inventory after excluding the 67 earlier boxes, all at Z = 10192.

## Limits and earlier work

The **Native patch** link on the overview opens a separate 2.4 µm scan example with the original four VC3D guide marks.
Choose **Largest depth jump** to inspect sections 27 and 28.
The largest change in depth is 35.51 voxels, and the 95th percentile is 8.03 voxels.
The corresponding v4 values are 43.82 and 12.13 voxels.
It is unlabeled geometry, and the benchmark covers one Z band on one scroll.
Writing-face accuracy, readable ink, tracer time saved and independent adoption remain unmeasured.

The [v5 protocol and exact regional counts](surface-spatial.md#results) include the earlier 20 and the former v4 test 16, both used for v5 validation.
The [Center v2 protocol](surface-validation.md), [v3 independent miss on both goals](surface-ridge.md#results), and [v4 independent miss on accuracy](surface-context.md#results) remain available.

## Reproduce the result

Use the shipped CPU weights and the [locked procedure](surface-spatial.md) from the source archive.

```sh
python -m pip install -r requirements-spatial.txt
python surface_spatial_benchmark.py fresh --output outputs/spatial-fresh.json
```

The scoring command retrieves and verifies the pinned official inputs by default.
The source and aggregate evidence packages omit scan imagery.
Development and evaluation used AI assistance.

## Data and attribution

This work uses Scroll 1 (PHerc. Paris. 4) from EduceLab-Scrolls, © EduceLab / University of Kentucky, provided through the Vesuvius Challenge.
The [scan data terms](https://dl.ash2txt.org/LICENSE.txt) apply to the downloaded data.
See Parsons, S., Parker, C. S., Chapman, C., Hayashida, M., & Seales, W. B. (2023).
[EduceLab-Scrolls: Verifiable Recovery of Text from Herculaneum Papyri using X-ray CT](https://doi.org/10.48550/arXiv.2304.02084).
