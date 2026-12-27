"""Portable, site-relative receipts with read compatibility for the legacy store."""
from __future__ import annotations

import json
from pathlib import Path, PureWindowsPath
import shutil
import uuid

from .downloads import atomic_json, safe_name, sha256


def site_dir(root: Path, source: str, site: str) -> Path:
    if source not in {"network", "ornl_v2", "ornl_v3"}:
        raise ValueError("未知数据源")
    base = root / source / safe_name(site)
    if base.resolve() != base:
        raise ValueError("站点目录不能重定向到另一个位置")
    return base


def _location(base: Path, name: str, value: str, folder: str) -> tuple[Path, bool]:
    """Resolve only the expected filename under this site, never a foreign old path."""
    name = safe_name(name)
    path = Path(str(value).replace("\\", "/"))
    legacy = path.is_absolute() or PureWindowsPath(value).is_absolute()
    if legacy:
        # Early stores also allowed files directly in the site directory.
        parent = path.parent
        if parent.name == folder:
            parent = parent.parent
            relative = Path(folder) / name
        else:
            relative = Path(name)
        if parent.name != base.name or parent.parent.name != base.parent.name or path.name != name:
            raise ValueError(f"旧清单的来源、站点或文件名不符：{name}")
    else:
        relative = path
        if relative not in (Path(name), Path(folder) / name):
            raise ValueError(f"无效的站点相对路径：{name}")
    target = base / relative
    if target.resolve() != target:
        raise ValueError(f"清单路径重定向：{name}")
    return target, legacy and path != target


def load_manifest(base: Path, *, verify: bool = False) -> dict:
    """Return resolved paths in memory. Reading never modifies the stored receipts."""
    file = base / "manifest.json"
    if not file.exists():
        return {"files": {}, "images": {}}
    if file.resolve() != file:
        raise ValueError("清单不能重定向到其他位置")
    data = json.loads(file.read_text(encoding="utf-8"))
    if data.get("schema_version", 1) not in (1, 2):
        raise ValueError("未支持的站点清单版本")
    for collection, folder in (("files", "raw"), ("images", "images")):
        for name, row in data.setdefault(collection, {}).items():
            if row.get("filename", name) != name or row.get("source", base.parent.name) != base.parent.name:
                raise ValueError(f"文件名或来源与清单位置不符：{name}")
            target, moved = _location(base, name, row["path"], folder)
            if moved or verify:
                if not target.is_file() or not row.get("sha256") or sha256(target) != row["sha256"]:
                    raise ValueError(f"文件缺失或 SHA-256 不匹配，无法迁移：{name}")
            row["path"] = str(target)
            if row.get("archive"):
                previous = row["archive"]
                archive = PureWindowsPath(previous).name
                if archive not in data["files"]:
                    raise ValueError(f"清单缺少对应的月包：{archive}")
                row["archive"] = str(_location(base, archive, previous, "raw")[0])
    return data


def save_manifest(base: Path, data: dict) -> str | None:
    """A write upgrades old absolute references only after a local backup."""
    path = base / "manifest.json"
    result = {**data, "schema_version": 2}
    for group in ("files", "images"):
        result[group] = {}
        for name, row in data.get(group, {}).items():
            stored = dict(row)
            for key in ("path", "archive"):
                if stored.get(key):
                    stored[key] = Path(stored[key]).relative_to(base).as_posix()
            result[group][name] = stored
    backup = None
    if path.exists() and data.get("schema_version") != 2:
        backup = base / f"manifest-v1-{uuid.uuid4().hex[:12]}.bak"
        shutil.copyfile(path, backup)
    atomic_json(path, result)
    data["schema_version"] = 2
    return backup.name if backup else None
