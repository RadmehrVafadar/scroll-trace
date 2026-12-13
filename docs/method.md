# Scan, detector and evaluation

Scroll Trace follows an intensity ridge and checks each step against independently annotated papyrus sheets.

## Why

When nearby sheets touch or pass close together, a tracker can follow a bright structure onto another sheet.
An alert based on motion alone also responds to large moves within a single sheet.
The published instance masks make both errors visible.

## How it works

1. The builder fetches the CT and harmonized instance mask for each of five cubes, pins each file by SHA-256, and checks the NRRD dimensions, encoding and voxel types.
2. Each replay starts at one fixed seed and advances one column at a time through a 2D CT section.
3. The tracker considers rows within 10 pixels of the previous row.
   It chooses the largest 3 × 3 mean CT intensity minus two intensity units per pixel of vertical travel.
   It breaks ties by proximity and then by smaller row index.
   Neighborhood sampling replicates border pixels.
4. The original detector raises an alarm when the absolute row displacement reaches 6 pixels.
   CT gap contrast raises an alarm at 10%.
   The combined detector uses this gap rule on larger moves and a CT texture score on zero- and one-pixel moves.
   Manual labels provide training examples in the development cubes, independent evaluation answers in C and D, and the overlay in the replay.
5. At each pair of consecutive points, a change between two nonzero manual sheet IDs counts as a crossing.
   A flagged crossing is a catch, an unflagged crossing is a miss, and a flag between identical IDs is a false alarm.
   Label zero means unannotated and the corresponding comparison is unscored.

All coordinates in this project are zero-based and local to the cube.
A column increments the fastest NRRD storage axis, a row increments the second axis, and a section increments the third.
The first displayed point is a seed, so its displacement is undefined and the chart starts at zero.
The chart and slider cover the entire selected trace.
The amber dot marks the same column in the CT image and the detector chart.
Click the image to move to the nearest displayed trace column or use the arrow buttons for single-column steps.
The results table groups detectors by test region and gives the combined counts for C and D.

## Tech

For each step, the CT gap detector samples the original volume at the two tracker rows and every interior row.
At each probe it averages the current and preceding CT columns to reduce noise.
The contrast is the intensity drop to the darkest row, divided by the dimmer of the two endpoint intensities, expressed as a percentage.
A black endpoint or a step narrower than two pixels yields zero contrast.
Probes extend along eight directions in the section/column plane, at offsets of 8, 12, 16, 20 and 24 grid increments.
The maximum of the eight directional medians measures whether a dark gap extends beyond the immediate step.
Directions leaving the cube are skipped, and scores are truncated to hundredths of a percentage point.
The contrast measures image structure and has no probabilistic calibration.

The builder uses Python's standard library to decode the gzip-compressed NRRDs and write PNGs and HTML.
It embeds nine 256 × 256 CT sections and their overlays.
CT values from 45 to 220 map linearly to the grayscale display range, with values outside the window clipped.
Tracking uses the original 8-bit values.
The mint region is the starting sheet and the violet region, when present, is the other sheet encountered by the tracker.
The TypeScript viewer runs the threshold comparisons locally on precomputed displacement, gap contrast and texture scores.
For the combined detector, the chart divides each active score by its own cutoff so that the alert line always sits at 1×.
The compiled JavaScript ships with the source.

## Key files

- `detector.py` contains the ridge tracker, displacement and gap scores, and reference classification.
- `texture.py` measures 3D CT contrasts and applies the frozen trees in `texture-model.json`.
- `fit_texture.py` reproduces the fitted trees from the three development cubes.
- `scan_data.py` fetches and verifies the pinned sources and decodes the voxels.
- `evaluate.py` runs the paired spatial holdout and selects illustrative bookmarks.
- `build.py` prepares the cases, includes the evaluation, and writes the browser file.
- `viewer/viewer.ts` implements the replay, overlays, chart, and live threshold control.
- `tests/test_replay.py` checks every selected path point against the source mask and rebuilds the replay offline.
- `tests/browser.cjs` exercises the generated file with browser networking disabled.

## Decisions and gotchas

The three development examples were selected after searching real tracker runs for a stable manual sheet ID on either side of each highlighted step.
Every crossing and false alarm shown arises from the demo tracker on real CT pixels.
These handpicked examples illustrate mechanisms and do not estimate accuracy across a scroll.
The annotations identify sheets but do not supply a unique ideal centerline.
The tracker traces individual 2D sections and the gap detector uses neighboring 3D data.
Test B keeps the one-pixel example that the earlier gap detector missed.
The other bookmarks show the first qualifying event of the specified type, with five labeled points before and six from the event onward.
The replay trims each test trace to the continuous labeled run straddling the event.
The full paired evaluation includes every eligible step from the grid. [Fresh-region evaluation](texture-validation.md)

## Related

Data used in this demo were obtained from the EduceLab-Scrolls dataset, © EduceLab / University of Kentucky.
The scan is from PHerc. Paris 4 (Scroll 1), cube `01744_02256_04048`.
Manual sheet labels come from the Vesuvius Challenge harmonized volumetric-instance dataset. [Cube files](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/01744_02256_04048/) · [Annotation description](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/README.txt)

Parsons, S., Parker, C. S., Chapman, C., Hayashida, M., and Seales, W. B. (2023).
*EduceLab-Scrolls: Verifiable Recovery of Text from Herculaneum Papyri using X-ray CT*. [Dataset paper](https://doi.org/10.48550/arXiv.2304.02084)
