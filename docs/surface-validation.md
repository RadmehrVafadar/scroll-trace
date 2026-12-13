# Following the center of a sheet

This page documents the historical center and cautious methods.
The follow-up is in [guide-conditioned ridge tracing](surface-ridge.md).

Scroll Trace grows a candidate surface from one marked line on a CT scan.
Use **profile** for marks along a visible boundary, **center** for marks inside the papyrus, and **cautious** to leave gaps where the center estimate looks unreliable.
The output is a VC3D TIFXYZ directory.
A correct sheet ID describes a volume of material.
It cannot establish which face holds ink.

## Rebuild the example

Use Python 3.12 on a CPU.
No model download, preprocessing service or GPU is required.

```sh
python -m pip install -r requirements-surface.txt
python surface_review.py outputs/surface-review
```

Open `outputs/surface-review/review.html` locally.
The first build retrieves eight SHA-256-verified chunks totaling 16 MiB from the [2.4-micron PHercParis4 scan](https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHercParis4/volumes/20260411134726-2.400um-0.2m-78keV-masked.zarr/.zattrs).
To use a populated level-zero cache, pass `--cache PATH_TO_ZARR --offline`.
Use a fresh output directory for each build.

1. Rotate the sheet by dragging or pressing the arrow keys.
   Select **Flat** for the rectangular sampling grid.
   Its axes follow the mesh indices and can distort physical distances.
2. Move **Section** to check all 75 intersections.
   The amber line locates a cut, and the mint line shows the mesh on the lower copy of the same CT.
   Toggle **Original profile** for a second intersection in amber.
3. Move **CT offset** to inspect texture on either side of the mesh along the fixed guide normal.
   This changes only the display.
   The scale bar applies to the orthographic 3D view.
4. Choose **Most flagged** to go to the column with the most points withheld by the cautious rule.
   The orange tint covers those vertices on the center surface.
   Inspect unmarked areas too.
5. Open `scroll1-wide` in VC3D using [the import steps](surface-growth.md#rebuild-the-example), or save the selected method as a triangular OBJ.
   The viewer reconstructs XYZ from normal offsets rounded to 0.001 voxel.
   Use the float32 TIFXYZ files as the primary output.

The wide example uses four new marks inside a bright band on slice 12,160 of volume `20260411134726`.
Their full XYZ coordinates appear in `guide.json`.
The original edge example uses the first four marks from VC3D revision 27 of the local trace.
The two examples occupy the same previously mapped neighborhood.
The wide patch spans 0.137 mm² measured by summing its triangles, about 2.76 times the area of the original example.
These demonstrations have no independent sheet labels.

The fixed-window `cross-sections.png` shows six equally spaced columns and three views of the sheet.
The three float32 planes in `depths.tif` sample the CT at offsets of -8, 0 and +8 voxels from the exported mesh after midpoint interpolation.
The elongated patterns are consistent with papyrus texture.
Whether a particular fiber continues through this patch, and which side has writing, remain open questions.

## Use another guide

An ordered line can come directly from a VC3D point collection export with `control_points[].position` or from the compact `control_points[].xyz` format.
Select one collection by zero-based index when the export contains several.
Omit `--collection` for a compact guide.
Use native XYZ coordinates and a ZYX level-zero Zarr array, OME-Zarr group, public HTTP(S) URL or local NumPy crop.
For a crop, supply its first voxel in global XYZ with `--origin X Y Z`.

```sh
python surface_grow.py SCAN.zarr vc3d-points.json outputs/my-patch --collection 0 --mode center --review
python surface_grow.py SCAN.zarr outputs/surface-review/guide.json outputs/wide-copy --half-width 76 --mode center --review
```

The second command expects the same 2.4-micron volume as the example.
Running it against the local level-zero Zarr with a different crop origin reproduced the example within 0.001 voxel after float32 export.
Width and step are command options in voxels.
The defaults are 24 on each side and nominal spacing 2.
Both center modes and `--review` require 8-bit input.
The original profile remains the default.
The optional review contains local CT samples and should be handled under the source data terms.

## How tracing works

The [profile method](surface-growth.md#method) estimates a normal from nearby CT gradients, connects fixed marks and tracks short intensity profiles sideways.
Center tracing starts from these heights.
It estimates the foreground transition at the median CT value along the interpolated guide minus 20 gray levels.
On each normal ray a sigmoid with scale 11 weights the bright material.
A Gaussian with standard deviation 1.65 voxels favors samples near the current estimate.
Each of 12 iterations blends the intensity-weighted depth (55%) with the four neighboring heights (45%).
The guide row stays fixed and the normal displacement is bounded by the half-width.

The cautious rule compares the result against the profile trace and Farnebäck flow.
Its score combines twice the distance outside the interval between those two estimates, twice the flow-height gradient magnitude and the absolute along-guide center slope.
It subtracts the contrast between the flow position and the darkest nearby flank divided by 25.
The flank search spans seven voxels on each side.
After Gaussian smoothing with standard deviation 2.5 grid cells, values above 3 terminate the column in that direction away from the seed.
The rule is heuristic.
A missing vertex gets a zero mask and coordinates of -1 in TIFXYZ.
The center mesh remains available for inspection.

## Evaluation on 20 new regions

The parameters were developed on the original, A and B cubes and frozen before scoring the new panel.
The 20 cube IDs in `scan_data.SURFACE_TEST` were selected by location from the [public harmonized labels](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/).
After excluding the 15 previously used cubes, selection took one origin for each remaining first-coordinate value in ascending order, then filled the panel from all remaining candidates.
Each choice maximized the minimum Euclidean distance to prior and already selected origins, breaking ties lexicographically.
The 256-voxel boxes are disjoint from one another and from the earlier cubes.
The loader checks hashes, payload sizes and byte order and takes the high byte of 16-bit CT, including two uncompressed volumes.

The [existing guide sampler](surface-growth.md#test-protocol) uses manual IDs only to simulate four clicks on a sheet and score the results.
The methods see the four coordinates and CT.
The same six axis orders, two-voxel steps and 24-voxel half-width apply to all methods.
Each site off the guide row is eligible if the target ID occurs along the normal within 24 voxels.
The vertex is scored at its nearest voxel.
Of 867,024 attempted points, 847,067 were eligible.
Withheld points remain in the denominator.

| Method | Target | Target rate | Other sheet | Unlabeled | Blank | Traces touching another ID |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Optical flow | 717,742 | 84.73% | 5,145 | 124,180 | 0 | 211 |
| Original profile | 740,282 | 87.39% | 6,010 | 100,775 | 0 | 243 |
| Center | 796,548 | 94.04% | 14,354 | 36,165 | 0 | 353 |
| Cautious | 737,653 | 87.08% | 7,023 | 19,891 | 82,500 | 283 |

The center method gained 56,266 target points against the original profile.
It improved 1,021 traces, tied 148 and lost 79.
The median regional gain was 6.12 percentage points.
Omitting any one region leaves a pooled gain between 6.31 and 7.07 points.
The chart shows the tradeoff in every region.

![Paired target and other-sheet rates](surface-comparison.svg)

A single sheet switch can account for many wrong points.
Nearby traces can revisit the same physical area.
These are descriptive point counts from one scroll.
Interpreting 847,067 points as independent trials would overstate the evidence.

On the three development regions, the cautious rule reduced contacts from the original profile's 556 to 416 while increasing target hits from 136,193 to 140,209.
That advantage **did not repeat** on the 20 test regions.
As an inspection aid, its 82,500 flags included 7,331 of the center method's 14,354 wrong-sheet contacts.
That is 51.07% of the contacts in 9.74% of the eligible points.
The flags also withheld 58,895 correct points.
These figures do not measure time saved by a human reviewer.

## Native comparison

The six regions pinned with semantic masks use the first six matching public inputs in selection order.
Each contributed eight evenly spaced guide indices, chosen before reading scores.
The official VC3D tools at revision `e2dd154` built normal grids from the public automatic papyrus masks and ran GrowPatch from a three-row seed around the same four marks.
The configuration uses 17 generations, step 2 and random seed 7.
Triangle intersections use the same normal rays as the CT method, keeping the closest intersection to the starting grid.
All three seed rows are excluded for every method.

| Method | Target on 30,210 eligible rays | Target rate | Other sheet | Blank | Traces touching another ID |
| --- | ---: | ---: | ---: | ---: | ---: |
| GrowPatch | 26,147 | 86.55% | 56 | 31 | 4 |
| Original profile | 27,545 | 91.18% | 55 | 0 | 7 |
| Center | 29,100 | 96.33% | 197 | 0 | 9 |
| Cautious | 27,405 | 90.71% | 137 | 2,132 | 9 |

Center gained target hits over GrowPatch in all six regions, with 40 traces ahead, seven tied and one behind.
On just the 30,179 rays covered by both, center reached 96.34% and GrowPatch 86.64%.
GrowPatch touched other sheet IDs less often.
This test uses public binary masks, a short growth budget and a sheet-interior score.
It does not establish performance against a tuned production workflow or accuracy on the writing face.

For the larger 2.4-micron example, native `vc_tifxyz2obj` exported 5,775 vertices and 11,248 triangles.
All UV-indexed coordinates matched the saved TIFXYZ within 0.000001 voxel.
The Windows `vc_render_tifxyz` process wrote three readable 150 by 154 TIFFs and then exceeded a 120-second timeout.
The central TIFF had correlation 0.978 with direct trilinear CT samples at the 5,624 quad origins, with a median absolute difference of 1.98 gray levels out of 255.
This tests spatial registration only.

## Reproduce the comparison

```sh
python surface_validation.py --output outputs/results.json --details outputs/details.json --figure outputs/comparison.svg
python surface_review.py outputs/with-labels --details outputs/details.json
python surface_validation.py --bin-dir PATH_TO_VC3D_BIN --output outputs/with-native.json --details outputs/native-details.json
python -m unittest discover -s tests -p "test_surface*.py" -v
```

The third command requires the native binaries and downloads the six prediction masks on its first run.
Add `--offline` once all inputs are cached.
The full [aggregate report](surface-validation.json) includes separate regional counts, traces touching other sheets and the common-ray comparison.
The labeled viewer cases are chosen after scoring by largest gain in target count, upper median gain and most center contacts with another sheet.
They illustrate the distribution.
Their OBJ coordinates are cube-local.
The three cases are excluded from parameter selection along with the rest of the test panel.

The native demonstrations come from the Vesuvius Challenge PHercParis4 volume.
The labeled evaluation uses EduceLab-Scrolls, © EduceLab / University of Kentucky.
See [data sources and attribution](surface-growth.md), the [annotation description](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/README.txt) and the [data terms](https://dl.ash2txt.org/LICENSE.txt).
The source archive omits CT, manual IDs, per-guide coordinates from the evaluation and rendered scan images.
