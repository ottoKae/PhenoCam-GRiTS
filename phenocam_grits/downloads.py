"""Verified, restartable downloads and bounded JPEG extraction.

Completed files are reused only if their SHA-256 still matches the receipt.
An interrupted file is restarted, never mistaken for a completed download.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import tarfile
from urllib.parse import urlsplit
import uuid

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


ALLOWED_HOSTS = {
    "phenocam.nau.edu", "phenocam.sr.unh.edu", "daac.ornl.gov",
    "daacweb-prod.ornl.gov", "data.ornldaac.earthdata.nasa.gov",
    "daacdata.apps.nccs.nasa.gov", "urs.earthdata.nasa.gov",
}
IMAGE_NAME = re.compile(r"^(?P<site>[a-zA-Z0-9_.-]+)_(?P<year>\d{4})_(?P<month>\d{2})_(?P<day>\d{2})_(?P<time>\d{6})\.jpe?g$", re.I)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + f".{uuid.uuid4().hex[:8]}.tmp")
    partial.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    os.replace(partial, path)


def safe_name(value):
    value = str(value)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,199}", value) or ".." in value:
        raise ValueError("无效的站点、ROI 或文件名")
    return value


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def image_timestamp(filename):
    match = IMAGE_NAME.match(Path(filename).name)
    if not match:
        return None
    parts = match.groupdict()
    try:
        return datetime.strptime(f"{parts['year']}-{parts['month']}-{parts['day']} {parts['time']}", "%Y-%m-%d %H%M%S").isoformat()
    except ValueError:
        return None


def _validate_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS or parsed.port not in (None, 443)
            or parsed.username or parsed.password):
        raise ValueError("下载 URL 必须来自 PhenoCam / ORNL 官方 HTTPS 数据源")


class Downloader:
    def __init__(self, timeout=60, max_file_bytes=20 * 1024**3):
        self.timeout = timeout
        self.max_file_bytes = max_file_bytes
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "PhenoCam-GRiTS/0.1 research-workbench"
        retry = Retry(total=2, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504],
                      allowed_methods=["GET"], respect_retry_after_header=True, raise_on_status=False)
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        self.earthdata_session = None

    def _session_for(self, url):
        if urlsplit(url).hostname != "data.ornldaac.earthdata.nasa.gov" or os.environ.get("EARTHDATA_TOKEN"):
            return self.session
        # Never open an interactive password prompt from the background worker.
        try:
            import earthaccess
        except ImportError:
            raise PermissionError("ORNL 下载请安装 earthdata 可选依赖并运行 login，或设置 EARTHDATA_TOKEN") from None
        if self.earthdata_session is None:
            strategy = "environment" if os.environ.get("EARTHDATA_USERNAME") and os.environ.get("EARTHDATA_PASSWORD") else "netrc"
            try:
                auth = earthaccess.login(strategy=strategy)
                if not auth.authenticated:
                    raise PermissionError
                self.earthdata_session = earthaccess.get_requests_https_session()
            except Exception:
                raise PermissionError("Earthdata 登录失败，请检查网络或运行 phenocam-grits login 重新授权") from None
        return self.earthdata_session

    def fetch(self, asset, destination, previous=None, progress=None):
        _validate_url(asset["url"])
        try:
            return self._fetch(asset, destination, previous, progress)
        except requests.RequestException as error:
            # Redirects may contain signed URLs. Persist only the origin and status.
            status = f"HTTP {error.response.status_code}" if error.response is not None else type(error).__name__
            raise OSError(f"{urlsplit(asset['url']).hostname} 下载失败 ({status})") from None

    def _fetch(self, asset, destination, previous, progress):
        destination = Path(destination)
        if (destination.exists() and previous and previous.get("url") == asset["url"]
                and previous.get("filename") == asset["filename"] and previous.get("sha256") == sha256(destination)
                and (asset.get("size_bytes") is None or asset["size_bytes"] == destination.stat().st_size)
                and asset.get("expected_sha256", previous["sha256"]) == previous["sha256"]):
            return {**previous, **asset, "path": str(destination), "size_bytes": destination.stat().st_size, "reused": True}
        url = asset["url"]
        headers = {}
        if urlsplit(url).hostname == "data.ornldaac.earthdata.nasa.gov":
            token = os.environ.get("EARTHDATA_TOKEN")
            if token:
                headers["Authorization"] = f"Bearer {token}"
        destination.parent.mkdir(parents=True, exist_ok=True)
        part = destination.with_name(destination.name + ".part")
        if part.is_symlink():
            raise ValueError("临时下载文件不能是链接")
        digest = hashlib.sha256()
        received = 0
        with self._session_for(url).get(url, stream=True, timeout=(15, self.timeout), headers=headers) as response:
            if response.status_code in (401, 403) and urlsplit(url).hostname.startswith("phenocam."):
                raise PermissionError(f"PhenoCam 拒绝下载 (HTTP {response.status_code})，请检查站点公开状态")
            if response.status_code in (401, 403) or urlsplit(response.url).hostname == "urs.earthdata.nasa.gov":
                raise PermissionError("ORNL 下载需要有效 Earthdata 登录。请设置 EARTHDATA_TOKEN 或使用 CLI login 配置会话后重试。")
            if response.status_code == 404 and asset.get("source") == "ornl_phenocam_v2":
                raise FileNotFoundError("ORNL v2.0 文件受限或已撤回 (HTTP 404)。请单独查询 v3.0。")
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").lower()
            if "text/html" in content_type:
                raise ValueError("服务器返回了 HTML 登录页/错误页，未将其保存为数据；请检查账户权限或数据 URL。")
            total = int(response.headers.get("Content-Length", "0") or 0)
            if total > self.max_file_bytes:
                raise ValueError("单文件超过 20 GiB；请缩小查询或通过 Python 调整 max_file_bytes")
            with part.open("wb") as output:
                first = True
                for chunk in response.iter_content(chunk_size=256 * 1024):
                    if not chunk:
                        continue
                    if first and chunk.lstrip().lower().startswith((b"<!doctype html", b"<html")):
                        raise ValueError("服务器返回 HTML 页面，下载未完成")
                    first = False
                    received += len(chunk)
                    if received > self.max_file_bytes:
                        raise ValueError("下载超出单文件大小限制")
                    output.write(chunk)
                    digest.update(chunk)
                    if progress:
                        progress(received, total or None)
            # Content-Length refers to encoded bytes if transfer is compressed.
            if total and not response.headers.get("Content-Encoding") and received != total:
                raise IOError(f"文件长度不匹配：{received} / {total}")
        if not received:
            raise ValueError("服务器返回空文件")
        if asset.get("size_bytes") is not None and asset["size_bytes"] != received:
            raise ValueError("下载文件字节数与上游元数据不符")
        if asset.get("expected_sha256") and digest.hexdigest() != asset["expected_sha256"]:
            raise ValueError("下载文件 SHA-256 与上游元数据不符")
        suffix = destination.suffix.lower()
        if suffix in (".jpg", ".jpeg", ".tif", ".tiff", ".png"):
            from PIL import Image
            with Image.open(part) as img:
                img.verify()
        elif suffix == ".json":
            json.loads(part.read_text(encoding="utf-8"))
        os.replace(part, destination)
        return {**asset, "path": str(destination), "size_bytes": received,
                "sha256": digest.hexdigest(), "downloaded_at": utc_now(), "reused": False}


def extract_images(archive, destination, start_date, end_date, site, mode="midday", step_days=1, max_images=10000,
                   *, previous=None, archive_sha256=None):
    """Extract only regular, expected JPEGs; never extract tar member paths.

    Archives are retained. Output JPEGs are flattened using validated basenames.
    Noon selection uses timestamps in local standard time, not UTC.
    """
    start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    if start > end or step_days < 1 or mode not in {"midday", "all"}:
        raise ValueError("无效的影像筛选范围")
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    selected = {}
    with tarfile.open(archive, "r:gz") as tf:
        for count, member in enumerate(tf):
            if count > 200000:
                raise ValueError("压缩包条目过多")
            parts = PurePosixPath(member.name.replace("\\", "/"))
            if parts.is_absolute() or ".." in parts.parts or ":" in member.name:
                raise ValueError("压缩包包含不安全路径")
            if member.issym() or member.islnk():
                raise ValueError("压缩包不允许链接条目")
            name = parts.name
            stamp = image_timestamp(name)
            if not member.isfile() or not stamp or IMAGE_NAME.match(name).group("site") != site:
                continue
            day = date.fromisoformat(stamp[:10])
            if not start <= day <= end or (day - start).days % step_days:
                continue
            if member.size > 100 * 1024**2:
                raise ValueError("单张影像超过 100 MiB")
            key = day.isoformat() if mode == "midday" else name
            moment = datetime.fromisoformat(stamp)
            distance = abs(moment.hour * 3600 + moment.minute * 60 + moment.second - 43200)
            if key not in selected or (mode == "midday" and distance < selected[key][0]):
                selected[key] = (distance, member, name, stamp)
            if len(selected) > max_images:
                raise ValueError("需要提取的影像超过上限，请缩小时间范围")
        results = []
        for _, member, name, stamp in sorted(selected.values(), key=lambda item: item[3]):
            target = destination / safe_name(name)
            old = previous.get(name) if previous else None
            if (archive_sha256 and old and old.get("archive_sha256") == archive_sha256
                    and target.is_file() and not target.is_symlink() and sha256(target) == old.get("sha256")):
                results.append({**old, "path": str(target), "archive": str(archive), "reused": True})
                continue
            stream = tf.extractfile(member)
            if stream is None:
                continue
            part = target.with_name(target.name + ".part")
            if part.is_symlink():
                raise ValueError("临时解压文件不能是链接")
            with stream, part.open("wb") as output:
                while chunk := stream.read(1024 * 1024):
                    output.write(chunk)
            from PIL import Image
            with Image.open(part) as img:
                img.verify()
            os.replace(part, target)
            results.append({"filename": name, "path": str(target), "date": stamp[:10],
                            "timestamp": stamp, "sha256": sha256(target), "archive": str(archive),
                            "archive_sha256": archive_sha256, "reused": False})
    return results
