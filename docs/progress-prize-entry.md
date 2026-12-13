# Four marks to a papyrus surface

December 2026 Vesuvius Challenge Progress Prize

## Contribution

Scroll Trace grows a small patch of papyrus from four marks along a visible sheet in a CT scan.
An annotator can start with an ordinary scan, mark one line, and open the resulting surface in VC3D to inspect it from the front and in cross-section.
The tool runs on a CPU and needs no pretrained model, separate surface prediction, or normal-grid files.
This gives an annotator a way to explore a patch even when a prediction volume is unavailable.
The tool can read the neighborhood of the marks directly from a public scan URL.

The demonstration uses the 2.4-micron scan of PHercParis4, volume `20260411134726`.
Four marks produced a 49 by 49 mesh covering roughly 0.050 mm² in a previously mapped part of Scroll 1.
VC3D imported the mesh and rendered three slices from the original scan.
The same example can be rebuilt from 16 MiB of verified source chunks.
Reading the live public volume through the general tool reproduced the same VC3D mesh byte for byte.

The quantitative test used five different regions of the EduceLab-Scrolls PHercParis4 data, with manual sheet labels reserved for scoring apart from four simulated clicks per trace.
Across 244 seeded surfaces, 155,142 of 170,575 eligible points landed on the intended sheet (90.95%).
Dense optical flow from the same marks reached 150,021 points (87.95%), and straight extension reached 140,049 (82.10%).
The grower gained target hits in all five regions.
It also landed on another labeled sheet 370 times versus 294 for optical flow.
The evidence packet shows a case where it follows the sheet better and another where it drifts.

We also ran the official VC3D GrowPatch tool with the public predicted papyrus masks on 32 of those patches.
Across 20,369 locations covered by both meshes, four-mark growth reached the intended sheet at 89.75% and GrowPatch at 88.57%.
GrowPatch had fewer contacts with another labeled sheet, 34 versus 85.
Most of the gain over GrowPatch came from one region.

The demonstrated use is short-range geometry for unwrapping.
The evidence covers one scroll, and improvement in readable text or annotator time has yet to be measured.
The four demonstration marks and the mesh are candidate annotations.
The tool and evaluation were developed with AI assistance.

## Reproduce it

```sh
python -m pip install -r requirements-surface.txt
python surface_example.py outputs/my-scroll1-patch
```

Open `surface-check.png` in that folder to see the original CT beside three intersections through the mesh.
The `scroll1-sheet` subfolder is the importable VC3D surface.
The walkthrough documents input coordinates, data provenance, the five-region results, and the native comparison. [Method and reproduction](surface-growth.md) · [Machine-readable results](surface-results.json)

The local organizer evidence packet includes the mesh, the grayscale renders, a native VC3D view, both the favorable and unfavorable held-out examples, and the per-surface counts.
The separate source archive contains the scripts and aggregate results and fetches the scan from the original data host. [Vesuvius data terms](https://dl.ash2txt.org/LICENSE.txt)

## Submission status

The December form requires a public URL for this version of the contribution, a submitter name and email, a team description, and the submitter's agreement to the prize terms.
The submission deadline is December 31, 2026 at 11:59 p.m. Pacific. [December submission form](https://docs.google.com/forms/d/e/1FAIpQLSf79zOCx905RYLP0LnlKZpOrlQfCu1oI7hApFwiQAPDJSwiew/viewform) · [Progress Prize rules](https://scrollprize.org/prizes#progress-prizes)
