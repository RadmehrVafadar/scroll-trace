# Scroll Trace

This local demo compares a CT-only ridge tracker with manual papyrus sheet IDs.
A Python builder packages the data, HTML, CSS, and compiled TypeScript into one browser file.

## Commands

```sh
python build.py                         # fetch the pinned cubes and build all nine replay cases
python build.py --offline               # regenerate from the ten cached NRRDs
python evaluate.py --offline            # recompute all three detectors on the fixed grid
python -m unittest discover -s tests -v  # run unit and real-data checks after building
python -m unittest discover -s tests -k uniform_ct  # check border behavior on one flat CT section
ruff check .                            # lint Python
npm ci                                  # install optional viewer development tools
npm run check:viewer                    # type-check the viewer
npm run build:viewer                    # refresh the JavaScript embedded by the builder
npx playwright install chromium         # install the browser for the optional UI checks
npm run test:viewer                     # exercise replay.html offline after rebuilding it
```

## Repo map

```text
detector.py       Ridge tracking, displacement and gap contrast scoring
texture.py        Small-step CT features and frozen tree inference
fit_texture.py    Optional training on the original, A and B cubes
scan_data.py      Pinned CT and label inputs
evaluate.py       Paired spatial holdout evaluation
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
