# Changelog

## Unreleased

- Apply the [GRiTS Noncommercial Software License 1.0](LICENSE) to project-owned
  code starting with `0.1.0rc4`. Commercial use and paid delivery are
  prohibited. Prior grants and third-party terms remain in force.

## 0.1.0-rc.3 (2026-12-27)

Python package version `0.1.0rc3`. Existing data directories remain usable. See the [Look Rock case](docs/LOOK_ROCK.md) for coverage checks, daily table checksums and six photo dates.

- Feature Look Rock’s 2000–2022 station timeline in both READMEs. Keep Shangqiu as the pixel-level check.
- Follow same-host HTTP pagination links over HTTPS when the Network catalogue spans multiple pages.
- Restrict published documentation and figures to reviewed paths. Check that private reports, local settings and data stay out of the release.
- Select a single active ROI using the requested dates. Ambiguous exports require `--roi`. Check input hashes and report `usable_rows` separately. Long exports no longer run the photo review calendar. Reject duplicate daily records and require text reviewer IDs for first-bare references.
- Preserve missing and explicit zero quality flags in `timeline` and count supplied flags by input.
- Keep the previous complete catalogue when a later page fails. Parse each month once for all-frame plans. Verify reused files without rewriting the original receipt.
- Print concise CLI results for processing and photo reviews. Keep raw upstream contact records out of catalogues, queries and plans. Scripts consuming full CLI JSON should use the exported files or the Python API.
- Write CSV files with the standard library and remove the pandas dependency.

## 0.1.0-rc.2

Python package version `0.1.0rc2`. Existing data directories remain usable. Use a fresh clone for the new public history. Save local changes and observations before replacing a checkout.

- Export station coverage by year and month with `timeline`. Count each calendar day once while retaining all ROI observations, quality flags and daily table checksums.
- Check exact photo matches and active masks with the [Shangqiu example](docs/SHANGQIU.md). The bilingual README shows a static preview.
- Record photo evidence with `review`, verify a season with `audit`, and export reduced label records with `export-labels`.
- Limit the public release to the command line and Python library. Verify Git, wheel and source archive contents in CI.

## 0.1.0-rc.1 (withdrawn)

The first candidate introduced Network and ORNL DAAC discovery, download plans, checksum-based reuse, monthly image extraction and evidence-based harvest interpretation. Its tag and downloads were retired for the CLI-only distribution.

**Known limitation.** Access to fresh ORNL v2.0 downloads was restricted during acceptance. Historical manifests and local observations remain usable. See [validation](docs/VALIDATION.md) before choosing a source.
