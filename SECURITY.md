# Security and privacy

Use a dedicated data directory on a trusted workstation. Public releases contain the CLI and Python library. The example figures are static images.

- Use your own Earthdata account in your terminal. Keep credentials and tokens outside the project. The CLI uses the earthaccess login flow or an existing token for protected NASA data.
- Choose a dedicated data root. Plans, jobs, caches, original photos, annotations, screenshots and migration backups can contain local paths, site contacts or reviewer details. Keep them out of public issues and commits. The SHA-256 values and dates in a timeline report may also reveal which site you studied.
- The CLI prints a summary for `process`, reduced fields for `review` and `annotate`, and an evidence check for `audit`. Local paths can still appear in output destinations and errors. Remove them before sharing a terminal capture. The Python API and local files retain more detail.
- The default share CSV omits free-text notes, reviewer fields, paths and nested evidence. It retains identifiers, dates and image names. Review each export before sharing. The CLI option `--private` and the default Python `AnnotationStore.export_csv()` produce local records. Use `share=True` in Python for the reduced fields.
- Use only trusted plans and stores. A SHA-256 comparison verifies content against a recorded value. A local receipt cannot authenticate a file when both have been changed.

Keep the data root outside the checkout. Ignore rules cover common data directories, credentials and unreviewed documents. They cannot protect material already tracked, forced into a commit or published in an earlier release. Inspect staged changes and both built archives before publication.

For a suspected security issue, use [GitHub private vulnerability reporting](https://github.com/ottoKae/PhenoCam-GRiTS/security/advisories/new) if enabled. If unavailable, open an issue requesting a private contact method without details of the issue. Include the release, operating system and a minimal synthetic reproduction in the private report. Never include passwords, tokens, signed URLs or raw data.
