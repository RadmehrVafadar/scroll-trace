# Scroll Trace

This project grows local VC3D meshes from CT and compares the results with manual papyrus sheet IDs.
A Python builder packages the data, HTML, CSS, and compiled TypeScript into one browser file.

## Commands

```sh
python build.py                         # fetch the pinned cubes and build all nine replay cases
python build.py --offline               # regenerate from the ten cached NRRDs
python evaluate.py --offline            # recompute all three detectors on the fixed grid
python evaluate.py --continuation       # compare ridge continuation on five development cubes and E/F
python ridge_audit.py calibrate --offline --output docs/ridge-audit.json  # run every ridge check on E/F
python ridge_audit.py holdout            # apply the frozen ridge-only cutoff on G
python ridge_percentile.py calibrate --offline --output docs/ridge-percentile-calibration.json  # fit the regional percentile on E/F
python ridge_percentile.py g --offline  # check the known one-pixel jump on G
python ridge_percentile.py holdout      # apply the frozen percentile on H
python crossing_audit.py calibrate --offline --output docs/flank-calibration.json --h-ranks docs/h-ridge-ranks.csv  # audit H and fit the flank rule
python crossing_audit.py holdout        # apply the frozen CT rule on I
python inspect_crossing.py --offline    # render the H crossing and false alarm locally
python -m pip install -r requirements-surface.txt  # optional surface tools and comparisons
python -m pip install -r requirements-spatial.txt  # dependencies for the v5 viewer and tracer
python surface_spatial_demo.py           # build the standalone exhibit and TIFXYZ in private-preview/
python -m pip install -r requirements-ridge.txt  # guide-conditioned ridge tracing
python surface_example.py outputs/my-scroll1-patch  # grow and inspect a real four-mark surface
python surface_review.py outputs/surface-review  # produce a mesh, three depths and an offline inspection page
python surface_validation.py --output outputs/validation.json --details outputs/details.json  # score 20 regions
python surface_benchmark.py holdout --output outputs/surface-test.json  # evaluate five disjoint regions
python diagnose_texture.py --offline    # compare equal-sized A/B fits with the optional training dependencies
python -m unittest discover -s tests -v  # run unit and real-data checks after building
python -m unittest discover -s tests -k uniform_ct  # check border behavior on one flat CT section
ruff check .                            # lint Python
npm ci                                  # install optional viewer development tools
npm run check:viewer                    # type-check the viewer
npm run build:viewer                    # refresh the JavaScript embedded by the builder
npx playwright install chromium         # install the browser for the optional UI checks
npm run test:viewer                     # exercise replay.html offline after rebuilding it
npm run test:exhibit                    # verify the lens, playback, 3D link and all regional rates
npm run test:spatial-demo               # check the v5 inspector and native mesh export
npm run test:surface                    # check the generated outputs/surface-review/review.html offline
```

## Repo map

```text
detector.py       Ridge tracking, displacement and gap contrast scoring
continuation.py   Small-step CT ridge continuation across sections
texture.py        Small-step CT features and frozen tree inference
fit_texture.py    Optional training on the original, A and B cubes
scan_data.py      Pinned CT and label inputs
evaluate.py       Paired spatial holdout evaluation
ridge_audit.py    Ungated ridge audit on E/F and frozen evaluation on G
ridge_percentile.py  Regional percentile calibration on E/F and evaluation on G/H
crossing_audit.py    Per-edge H ranks, CT flank rule and fresh I evaluation
inspect_crossing.py  Paired CT and sheet-label crops from the H audit
surface_grow.py      Grow a TIFXYZ sheet from a local CT scan and a guide
surface_center.py    Refine local centers and mask uncertain paths
surface_ridge.py     Follow a guide-conditioned CT ridge across neighboring rays
surface_ridge_train.py  Refit ridge candidate scoring on the original 15 regions
surface_ridge_benchmark.py  Compare locked methods on the previous and fresh panels
surface_spatial_demo.py  Build the private Spatial v5 demo and native VC3D mesh
surface_exhibit.py   Verify the overview and test report and package the offline chapters
surface_review.py    Create the wide patch, inspection page and CT plate
surface_validation.py  Score the twenty-region panel and optional native subset
surface_example.py   Rebuild the 2.4-micron Scroll 1 patch and CT views
surface_benchmark.py  Fixed guide sampling, three CT references and manual-label scoring
surface_native_benchmark.py  Compare the result with VC3D GrowPatch at the same locations
surface_report.py    Aggregate the two comparisons and illustrate a gain and a loss
build.py          Case definitions and single-file build
viewer/           HTML template, CSS, TypeScript and the compiled viewer
tests/            Detector, source-data and browser checks
docs/             Method and data provenance
```

## Conventions

- Keep manual instance labels out of tracker input so crossing checks stay independent.
- Keep scan data and the generated replay out of source archives as required by the source data terms.
- Compile viewer changes before rebuilding the replay so the HTML includes the current behavior.

## Docs

- Before editing the tracker, case seeds or coordinate mapping, read [the method](docs/method.md).
- Before interpreting the small-step model or reproducing C and D, read [the fresh-region protocol](docs/texture-validation.md).
- For the earlier two-detector comparison, read [the original protocol](docs/validation.md).
- Before changing the small-step continuation rule or scoring E and F, read [the continuation experiment](docs/continuation-validation.md).
- Before auditing the texture floor or testing the ridge-only rule on G, read [the ridge audit](docs/ridge-audit.md).
- Before testing the regional ridge percentile, read [the percentile experiment](docs/ridge-percentile.md).
- Before interpreting H's ranks or testing I, read [the flank experiment](docs/flank-validation.md).
- Before using tracker results to assess mesh review, read [the mesh evidence assessment](docs/mesh-review-evidence.md).
- Before changing the surface grower or evaluating a new region, read [the four-mark experiment](docs/surface-growth.md).
- Before changing center refinement, review flags or the follow-up panel, read [the center protocol](docs/surface-validation.md).

- Before changing ridge tracking or scoring new input cubes, read [the ridge protocol](docs/surface-ridge.md).

- Before changing the context model, decoder or v4 split, read [the contextual tracing protocol](docs/surface-context.md).

- Before changing the interactive demo, read [the chapter and sampling notes](docs/surface-spatial.md#inside-the-demo).
- Before evaluating v5, read [the spatial tracing protocol](docs/surface-spatial.md) and verify its sealed-panel lock.
