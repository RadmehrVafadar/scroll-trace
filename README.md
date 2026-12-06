# Scroll Trace

An offline replay of a brightness tracker crossing the layers of a real Herculaneum scroll.

Open the replay at the one-pixel crossing in Test B.
Switch the detector between **CT gap + texture** and **CT gap contrast** to see why the verdict changes.

## Features

- Replay nine real trace examples, including a zero-pixel miss, a false alarm and a one-pixel catch from previously unused regions.
- Scrub or click a column, hide the manual labels, and inspect both sides of a crossing.
- Adjust a detector cutoff and compare its decisions with the frozen benchmark in the results table.

## Results

The texture model learned from the original cube and regions A and B.
On B it recovered 35 of 89 crossings that move zero or one pixel, while flagging 0.95% of same-sheet steps overall.
On the two untouched cubes it recovered one of 119 such crossings and added 83 false alarms to the gap detector.

| Detector | 0 px caught on C + D | 1 px caught on C + D | All caught on C + D | False alarms on C + D |
| --- | ---: | ---: | ---: | ---: |
| Step size | 0/67 | 0/52 | 386/564 | 1,746 |
| CT gap | 0/67 | 0/52 | 327/564 | 753 |
| CT gap + texture | 0/67 | 1/52 | 328/564 | 836 |

Choose **Test B · 0 px** to see a sheet change on the same row.
Choose **Test C · false alarm** to see a high texture score on a single sheet.

## Quick start

**Ready-built copy.** Double-click `replay.html` to open it in your browser.
Everything needed for playback is embedded in that file.

**Source ZIP.** Extract the archive, open a terminal in the folder containing `build.py`, and run the following command with Python 3.10 or newer.

```sh
python build.py
```

On Windows with the Python launcher, `py -3 build.py` also works.
On macOS or Linux, the command may be `python3 build.py`.
The first build downloads about 78 MB directly from the Vesuvius Challenge, verifies all ten source files, and writes `replay.html`.
It scores the replay traces locally and embeds the recorded benchmark.
Run `python evaluate.py --offline` to recompute all four comparison regions.
After the first build, `python build.py --offline` regenerates the replay from the cache.
The builder uses Python's standard library and the compiled viewer included in the source.

## Docs

- [Scan, detector and evaluation](docs/method.md) covers the raw data, coordinates, scoring, and source credits.
- [Small-crossing validation](docs/texture-validation.md) gives the fit, frozen cutoff, fresh-region results and reproduction commands.
- [Original CT gap validation](docs/validation.md) records the earlier test on A and B.
- [Source cube](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/01744_02256_04048/) contains the original CT and human-labeled sheet IDs.

After a detector change, run `python evaluate.py --output docs/texture-results.json`, rebuild, and run `python -m unittest discover -s tests -v`.
To edit the viewer, run `npm ci`, `npm run build:viewer`, then rebuild the HTML with Python.
The source archive contains the code, fitted weights and benchmark results.
The source server requires written approval to redistribute its scan data, which are embedded in the generated replay. [Data terms](https://dl.ash2txt.org/LICENSE.txt)
