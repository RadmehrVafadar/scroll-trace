# Scroll Trace

Grow a papyrus surface from four marks, check it against the original CT, and export a mesh for VC3D.
Spatial v5 runs on a CPU and uses only CT and the four marks at prediction time.

## Try Spatial v5 on Scroll 1

Use Python 3.12 from the source directory.

```sh
python -m pip install -r requirements-spatial.txt
python surface_spatial_demo.py
```

Open `private-preview/review.html` in a browser.
Drag the 3× lens over the cross-section of Scroll 1.
Choose **Play the trace** to follow the two paths through 28 real CT sections.
White rings mark points on another sheet.
Pause at section 15 and choose **Inspect section** to find the same spot in 3D.

**Failure** shows a second trace where the new model loses target points.
**Results** compares the methods on 13 previously unseen regions.
The **Native patch** link opens a separate, unlabeled surface from four VC3D marks.
Use **Largest depth jump** to see the discontinuity between sections 27 and 28.

The first run fetches a cross-section of the whole roll, eight native CT chunks and one earlier labeled cube from the official Vesuvius Challenge servers.
The generated HTML contains all its fonts, data and controls and needs no network access.
Keep the generated review and meshes private.
The folder contains the native v5 TIFXYZ mesh in full scan XYZ and a JSON record of the guide and the examples.
Use **Save mesh** in the viewer to export the selected surface as OBJ.

## Independent result

On 831 traces and 569,337 eligible rays, v5 hit 541,283 targets (95.073%) and made 1,830 contacts with other sheets (0.321%).
That is 11,286 more hits and 3,073 fewer contacts than Center v2 on the same rays.
Nine of 13 cubes individually met both project goals.
All 13 cubes are from one Z band of Scroll 1, and the native example still has a 35.51-voxel jump.

## Documentation

- [Use your own four marks, trace a scan, or reproduce the frozen scores](docs/surface-spatial.md)
- [Verify the demo and read the Progress Prize entry](docs/progress-prize-entry.md)
- [Earlier center method and review](docs/surface-validation.md), [v3 ridge results](docs/surface-ridge.md), and [v4 context results](docs/surface-context.md)
- [Earlier layer-jump replay and detector experiments](docs/replay.md)
- [EduceLab-Scrolls dataset](https://doi.org/10.48550/arXiv.2304.02084) and [source data terms](https://dl.ash2txt.org/LICENSE.txt)
