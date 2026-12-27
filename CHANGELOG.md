# Changelog

## 0.1.0-rc.2

Python package version `0.1.0rc2`. Existing data directories remain usable. Use a fresh clone for the new public history. Save local changes and observations before replacing a checkout.

- Export station coverage by year and month with `timeline`. Count each calendar day once while retaining all ROI observations, quality flags and daily table checksums.
- Check exact photo matches and active masks with the [Shangqiu example](docs/SHANGQIU.md). The bilingual README shows a static preview.
- Record photo evidence with `review`, verify a season with `audit`, and export reduced label records with `export-labels`.
- Limit the public release to the command line and Python library. Verify Git, wheel and source archive contents in CI.

## 0.1.0-rc.1 (withdrawn)

The first candidate introduced Network and ORNL DAAC discovery, download plans, checksum-based reuse, monthly image extraction and evidence-based harvest interpretation. Its tag and downloads were retired for the CLI-only distribution.

**Known limitation.** Access to fresh ORNL v2.0 downloads was restricted during acceptance. Historical manifests and local observations remain usable. See [validation](docs/VALIDATION.md) before choosing a source.
