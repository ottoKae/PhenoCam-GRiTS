"""Verify both release archives against the reviewed files in the checkout."""
import argparse
from pathlib import Path
import subprocess
import tarfile
import tomllib
import zipfile


ROOT = Path(__file__).resolve().parents[1]
TARGETS = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["hatch"]["build"]["targets"]


def check_paths(label, actual, expected):
    unexpected = set(actual) - expected
    missing = expected - set(actual)
    if unexpected or missing or len(actual) != len(set(actual)):
        raise SystemExit(f"{label}: duplicate paths or unexpected={sorted(unexpected)}, missing={sorted(missing)}")
    print(f"{label}: {len(actual)} paths checked")


def check(directory, tracked):
    modules = set(TARGETS["wheel"]["only-include"])
    source = set(TARGETS["sdist"]["only-include"])
    if not modules <= source or any(Path(p).parent.as_posix() != "phenocam_grits"
                                    or not p.endswith(".py") for p in modules):
        raise SystemExit("Wheel must contain only public Python modules present in the source archive.")
    for name in source:
        if name.endswith(("/server.py", "/test_server.py")) or name.startswith(("start_gui.", "tests/browser/")):
            raise SystemExit(f"Workstation file in distribution list: {name}")
        if name not in {"LICENSE", ".gitignore"} and Path(name).suffix not in {".py", ".md", ".toml", ".svg", ".png", ".lock"}:
            raise SystemExit(f"Unexpected release file: {name}")
    if tracked:
        paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().rstrip("\0").split("\0")
        check_paths("Git", paths, source | {".gitattributes", ".github/workflows/tests.yml"})
        private = {".env", ".netrc", "token.json", "review.json", "label.json", "harvest_private_a.csv",
                   "store/network/farm/raw/day.csv", "store/ornl_v3/farm/manifest.json", "store/exports/run.json",
                   "store/reviews/one.json", "store/annotations/one.json", "docs/local-notes.md",
                   "docs/ACCEPTANCE_ZH.md", "docs/evidence/log.json", "docs/references/source.md",
                   "notes.md", ".agents/skills/local/SKILL.md", ".codex/config.toml", ".claude/settings.json",
                   "private/session.json", "secrets.toml", ".env.local", ".pypirc", "_netrc",
                   "assets/draft.png", "phenocam_grits/server.py", "phenocam_grits/web/app.js", "start_gui.ps1"}
        ignored = subprocess.check_output(
            ["git", "check-ignore", "--no-index", "-z", "--stdin"], cwd=ROOT,
            input="\0".join([*paths, *sorted(private)]).encode() + b"\0",
        ).decode().rstrip("\0").split("\0")
        check_paths("Private paths ignored", ignored, private)
    wheel, = directory.glob("*.whl")
    archive, = directory.glob("*.tar.gz")
    with zipfile.ZipFile(wheel) as package:
        metadata = wheel.name.split("-py3-")[0] + ".dist-info/"
        files = {metadata + p for p in ("METADATA", "WHEEL", "RECORD", "entry_points.txt", "licenses/LICENSE")}
        check_paths("Wheel", package.namelist(), modules | files)
        for name in modules:
            if package.read(name) != (ROOT / name).read_bytes():
                raise SystemExit(f"Wheel source mismatch: {name}")
    with tarfile.open(archive, "r:gz") as package:
        prefix = archive.name.removesuffix(".tar.gz") + "/"
        members = [m for m in package if not m.isdir()]
        if any(not m.isfile() or not m.name.startswith(prefix) for m in members):
            raise SystemExit("Unexpected path or link in source archive")
        paths = [m.name.removeprefix(prefix) for m in members]
        check_paths("Source", paths, source | {"PKG-INFO"})
        for name in source:
            if package.extractfile(prefix + name).read() != (ROOT / name).read_bytes():
                raise SystemExit(f"Source mismatch: {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--tracked", action="store_true", help="Also check the Git index in a source checkout")
    args = parser.parse_args()
    check(args.directory, args.tracked)
