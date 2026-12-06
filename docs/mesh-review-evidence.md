# Can Scroll Trace help VC3D reviewers find sheet slips?

**Insufficient evidence for a Progress Prize submission claiming mesh-review gains.**
A search of the checkout and public releases on December 6, 2026 found real meshes, documented natural slips, and examples of reviewed clean surface.
The available records did not establish a spatially independent development and test set with both distinct, independently localized slip events and measurable reviewed clean area.

## Strongest lead

The FASP submission describes an operator locating natural sheet jumps in VC3D, placing points on either side, and selecting roughly 5 to 20 overlapping patches per jump for correction.
Its 237 coarse masks remove problematic areas.
For the six carefully reviewed and approved patches, the operator also masked areas outside the portion they checked.
The kept portions of those six are candidate clean controls.
The producer published an inspection image of an actual error. [Review procedure](https://github.com/hendrikschilling/FASP#43-check-for-errors) · [Operator's sheet-jump image](https://github.com/hendrikschilling/FASP/blob/main/imgs/sheet_jump.jpg)

I checked the 2,554,036,149-byte v1 patch archive's ZIP directory and the metadata of all 243 masked patches.
It contains 17,979 XYZ triplets, 17,979 patch metadata files and 243 masks.
Six masked patch records carry an approval tag.
The archive lists patch metadata as its only JSON files, and the masked-patch metadata has no event ID, reviewer point-pair list, or slip-type field.
The v1 sidecar mask directory contains hole, state and support rasters.
The author describes the state values as surface presence, quality and infill. [Archive and sidecars](https://dl.ash2txt.org/community-uploads/waldkauz/fasp/v1/) · [Release contents](https://github.com/hendrikschilling/FASP#submission-data)

Counting each coarse mask as a slip would count some incidents multiple times.
Using all its unmasked faces as clean would charge alerts on surfaces the operator never certified.
The missing link is a way to identify a distinct confirmed slip on the original mesh, identify its duplicate views, and associate it with the actual reviewed footprint.

## Other sources checked

| Source | What it can establish | Limit for a paired review test |
| --- | --- | --- |
| [Official Paris 4 curated datasets](https://scrollprize.org/data_datasets) and [TIFXYZ Doctor's reviewed-patch benchmark](https://github.com/aviad12g/tifxyz-doctor/blob/main/docs/reviewed-same-wrap-benchmark.md) | Real patches, same-winding annotations, overlap components and limited reviewed neighborhoods | The published positive cases in that benchmark are planted offsets. Patch verification alone supplies no location of a natural switch. |
| [ScrollAnchor](https://github.com/olgaiv39/scroll-anchor#validation-status) and its [external Alan evaluation](https://github.com/olgaiv39/scroll-anchor/blob/main/results/pherc-alan-relative-synchronization-20260831/SHORT_REPORT.md) | A relevant 3D CT-plus-mesh baseline, with review regions and a controlled real-CT experiment | Its real-cube switches are injected. The Alan set also uses synthetic switches. Render candidates require independent adjudication. |
| [PHerc. 1447 corrected windings](https://huggingface.co/datasets/YoussefMoNader/ink-8um-pherc1447-surfaces) | The author documents manual fixes to real switches, excursions into air gaps and wrong-face tracking | The release supplies edited geometry and ink-certainty masks. It does not identify the original faces of each slip or the mesh-review footprint. |
| [Phase-field and Pipeline 9 evaluation](https://github.com/7jycwjmbfn-eng/vesuvius-phase-field-winding/blob/main/docs/RESULTS.md) | Comparison with human-verified patch samples on actual pipeline surfaces | The two reported crops reuse the same Pipeline 9 samples in their overlap. Sample-level switch rates do not identify deduplicated review incidents with a reviewed clean-area denominator across independent regions. |

## What would make the comparison possible

A usable record identifies the pre-correction mesh version and CT registration, each independently confirmed natural slip's face/UV region or two-sided CT landmarks, and the faces checked clean.
Unreviewed and ambiguous areas need their own status.
Overlapping patches showing the same physical event need a shared identifier or a reviewer-confirmed correspondence.
Spatially disjoint development and test regions need both event and coverage records.

The relevant baseline is the 3D `scroll-anchor analyze` workflow.
On such records, adjacent flagged faces sharing an edge would form one review alert, with overlap copies consolidated in physical space and each reference slip credited at most once.
False alerts would be counted per cm² of reviewed clean triangles using the scan's physical spacing.
That would allow the numerical ceiling, CT-to-mesh sampling rule, matching tolerance and baseline settings to be fixed on development data before opening a held-out mesh.
The baseline-only and augmented mesh gains, losses and false-alert rates remain unmeasured.

## Reproduce the evidence check

The [tracker experiment](flank-validation.md#reproduce) reproduces H's two inspectable CT examples and the frozen test on I.
The grid samples labeled voxel pairs along a brightness tracker and provides a budget per same-sheet step.
It supplies neither mesh face identities nor reviewed area in cm².

To repeat the FASP inventory, download `autogen8_1217_ensemble.zip` from the v1 directory above and run this from its directory.
The script reads only member names and the metadata of masked patches.

```python
import json
from pathlib import PurePosixPath
from zipfile import ZipFile

with ZipFile("autogen8_1217_ensemble.zip") as archive:
    paths = {PurePosixPath(name) for name in archive.namelist()}
    masks = [p for p in paths if p.name == "mask.tif"]
    metadata = [json.loads(archive.read(str(p.with_name("meta.json")))) for p in masks]
    triplets = sum(p.name == "x.tif" and p.with_name("y.tif") in paths and p.with_name("z.tif") in paths for p in paths)
    print(triplets, len(masks), sum("approved" in m.get("tags", {}) for m in metadata))
    print(sorted({key for m in metadata for key in m}))
```

The expected counts are 17,979 XYZ triplets, 243 masked patches and six approvals.
