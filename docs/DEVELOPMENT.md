# Development and testing

[Overview](../README.md) · [Shangqiu case](SHANGQIU.md) · [Validation](VALIDATION.md) · [Reporting a problem](../SECURITY.md)

## Local environment

Use Python 3.11 or later and [uv](https://docs.astral.sh/uv/). From a clean checkout, run

```sh
uv sync --locked --extra test
uv run --no-sync python -m pytest -q -p no:cacheprovider
uv run --no-sync phenocam-grits --help
uv build
uv run --no-sync python tests/check_distribution.py dist --tracked
```

Use an empty distribution directory. The check compares the Git index with the release list, inspects both archives and compares the file contents with the checkout. Omit `--tracked` in an unpacked source distribution. CI runs on Ubuntu and Windows with Python 3.11, 3.12 and 3.13 and has read-only repository access.

Offline tests use temporary data, generated photos, local transfer fixtures and isolated manifests. The optional image comparison skips when its specific local pilot files are unavailable. For a live check, use a separate store and follow the [case](SHANGQIU.md). No account or original field data is distributed.

## Processing paths

| Module | Responsibility |
|---|---|
| `client.py` | Network catalogue, metadata cache and version-specific archive discovery |
| `downloads.py`, `storage.py` | Transfers, integrity checks, image selection and portable manifests |
| `pipeline.py` | Download plans, local files, processing and evidence checks |
| `timeline.py` | Daily observations and unique site dates across overlapping ROIs |
| `processing.py`, `samples.py` | Greenness, ROI statistics, candidate changes and site-year filtering |
| `reviews.py`, `annotations.py` | Photo review, evidence intervals, validation roles and exports |
| `cli.py` | Public command-line entry point |

## Photo reviews

Inspect the photos before recording any state. Work within one source, site, ROI and crop season. The following JSON illustrates the **synthetic** farm used in [protocol tests](../tests/test_harvest_protocol.py). The farm is a test fixture. Replace all example fields with your evidence. Review files are private.

`review.json` stores one image state. Use `standing_crop`, `harvest_in_progress`, `post_harvest_bare` or `unclear`.

```json
{
  "site": "farm", "source": "network", "roi": "AG_1000", "season_id": "season_1",
  "filename": "farm_2018_09_01_120000.jpg", "state": "standing_crop", "reviewer": "observer-a"
}
```

Run `review review.json` for each photo, then `audit` on the same local date interval. The audit rechecks file hashes. A date missing from the store can still have images on the provider's server. Inspect missing, unclear, stale and partly reviewed days before confirming anything.

`label.json` links two verified observations. The example assumes the synthetic date in between has a valid standing-crop review and the final date has a post-harvest bare-ground review.

```json
{
  "site": "farm", "source": "network", "roi": "AG_1000", "season_id": "season_1",
  "crop": "maize", "year": 2018, "crop_identity_confirmed": true, "reviewer": "observer-a",
  "last_unharvested": "2018-09-01", "first_harvested": "2018-09-03",
  "before_image": "farm_2018_09_01_120000.jpg", "after_image": "farm_2018_09_03_120000.jpg",
  "status": "confirmed", "confidence": "medium", "reference_method": "xu_zhu_2026_first_bare",
  "reference_date": "2018-09-03"
}
```

Use `annotate label.json` after checking the evidence. Keep `harvest_date` empty unless you can independently establish the operation date. First-bare references are for validation only. Check field boundaries independently before comparing a camera ROI with satellite pixels.

## Public files and private records

The six public files in `docs/` cover the CLI, Look Rock, Shangqiu, validation, photo interpretation and development. At the repository root, only the two READMEs, the changelog and the security policy are approved Markdown files. Keep original observations, reviewer notes, trial logs and reference copies in private storage. Publish only reviewed figures and reproducible summaries. To add a public guide or illustration, review its contents, allow the exact path in `.gitignore` and include it in the source distribution list in `pyproject.toml`. Check it with `git check-ignore --no-index` and the archive test.

## Release checks

1. Test the installed wheel outside the checkout and check the bilingual README links and figures. The public interface is the CLI and Python package.
2. Run the offline suite, compare file lists with `pyproject.toml`, then compare the installed example with the input hashes in the case. Record any upstream changes or access restrictions.
3. Publish only reviewed software, documentation, tests, approved illustrations, source and wheel archives and their checksums. Verify the downloaded artifacts. The software license applies to code. Each provider sets the terms for its observations.
