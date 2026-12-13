# Earlier layer-jump replay

The separate offline replay illustrates nine cases where a brightness tracker follows or switches layers in a Herculaneum scroll.
Open Test B at the one-pixel crossing and switch between **CT gap + texture** and **CT gap contrast**.
Scrub the columns, hide the labels, and adjust the cutoff to compare the detector with the frozen benchmark.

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

A follow-up tested whether two nearby ridges separate in adjacent CT sections.
On fresh regions E and F, the original texture detector and the candidate each caught 0/109 small crossings.
The candidate reduced false alarms from 869 to 851 across 105,826 same-sheet steps. [Diagnosis and fresh test](continuation-validation.md)

Running the ridge check on every small step recovered four of 98 crossings skipped by the texture floor.
At the previous false-alarm budget, the frozen ridge cutoff caught 0/53 small crossings on fresh region G and produced six small-step false alarms. [Ridge audit and region G results](ridge-audit.md)

A percentile calibrated on E and F recovered the 75.28% crossing on G with 25 small-step false alarms against a budget of 22.
On fresh region H it caught 0/59 and raised 35 false alarms against a budget of 21. [Regional percentile experiment](ridge-percentile.md)

H's strongest true crossing ranked 438th on ridge, while the one continuation caught ranked 11th on texture.
A CT flank check recovered that case on H and caught 0/51 on fresh region I with 15 false alarms against a budget of 19. [Ranks, CT examples and frozen test](flank-validation.md)
The available mesh-review records support an insufficient-evidence decision for a Progress Prize claim about reviewer benefit. [Mesh evidence assessment](mesh-review-evidence.md)

## Quick start

**Ready-built copy.** Double-click `replay.html` to open it in your browser.
Everything needed for playback is embedded in that file.

**Source ZIP.** Extract the archive, open a terminal in the repository root, and run the following command with Python 3.10 or newer.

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

- [Scan, detector and evaluation](method.md) covers the raw data, coordinates, scoring, and source credits.
- [Small-crossing validation](texture-validation.md) gives the fit, frozen cutoff, fresh-region results and reproduction commands.
- [Original CT gap validation](validation.md) records the earlier test on A and B.
- [Source cube](https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/01744_02256_04048/) contains the original CT and human-labeled sheet IDs.

After a detector change, run `python evaluate.py --output docs/texture-results.json`, rebuild, and run `python -m unittest discover -s tests -v`.
To edit the viewer, run `npm ci`, `npm run build:viewer`, then rebuild the HTML with Python.
The source archive contains the code, fitted weights and benchmark results.
The source server requires written approval to redistribute its scan data, which are embedded in the generated replay. [Data terms](https://dl.ash2txt.org/LICENSE.txt)
