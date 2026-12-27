"""Read-only discovery for the PhenoCam Network and ORNL v2 and v3 archives.

Network products are provisional. Each ORNL version is requested explicitly.
Image URLs come from the server's catalogue.
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_URL = "https://phenocam.nau.edu"
CMR_URL = "https://cmr.earthdata.nasa.gov/search"
ORNL_FILES_URL = "https://daacweb-prod.ornl.gov/cgi-bin/metadata/granule.py"
ORNL_DATAPOOL = "https://data.ornldaac.earthdata.nasa.gov/protected"
NETWORK_SOURCE = "phenocam_network_provisional"
V2_SOURCE = "ornl_phenocam_v2"
V2_DOIS = {"phenology": "10.3334/ORNLDAAC/1674", "imagery": "10.3334/ORNLDAAC/1689"}
V3_PRODUCTS = {
    "phenology": ("10.3334/ORNLDAAC/2389", "PhenoCam_V3"),
    "imagery": ("10.3334/ORNLDAAC/2364", "Phenocam_Images_V3"),
}
_SITE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
_ROI_RE = re.compile(r"[A-Za-z]{2,12}_\d{4}\Z")
_IMAGE_RE = re.compile(r"_(\d{4})_(\d{2})_(\d{2})_(\d{2})(\d{2})(\d{2})\.jpe?g$", re.I)


class DiscoveryError(RuntimeError):
    """An upstream catalogue failed or returned an unexpected representation."""


def _site(value: str) -> str:
    if not isinstance(value, str) or not _SITE_RE.fullmatch(value) or ".." in value:
        raise ValueError("Invalid PhenoCam site identifier")
    return value


def _roi(value: str) -> str:
    if not _ROI_RE.fullmatch(value):
        raise ValueError("ROI must look like AG_1000")
    return value


def _dates(start: str | date, end: str | date) -> tuple[date, date]:
    first, last = date.fromisoformat(str(start)), date.fromisoformat(str(end))
    if first > last:
        raise ValueError("Start date must not be later than end date")
    return first, last


def _number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (ValueError, TypeError):
        return None


def normalize_site(record: dict) -> dict:
    """Keep original metadata alongside stable names suitable for a map."""
    metadata = record.get("sitemetadata") or {}
    site = _site(record["Sitename"])
    return {
        "site": site,
        "latitude": _number(record.get("Lat")),
        "longitude": _number(record.get("Lon")),
        "elevation_m": _number(record.get("Elev")),
        "description": metadata.get("site_description") or "",
        "vegetation_type": metadata.get("primary_veg_type") or "",
        "secondary_vegetation_type": metadata.get("secondary_veg_type") or "",
        "dominant_species": metadata.get("dominant_species") or "",
        "date_first": record.get("date_first"),
        "date_last": record.get("date_last"),
        "utc_offset": record.get("utc_offset"),
        "active": record.get("active", False),
        "site_url": f"{BASE_URL}/webcam/sites/{site}/",
        "source": NETWORK_SOURCE,
        "raw": record,
    }


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.hrefs.extend(value for key, value in attrs if key == "href" and value)


def parse_roi_listing(html: str, site: str, roi_id: str | None = None) -> list[dict]:
    """Parse public directory links, rejecting parents, backups and off-site URLs."""
    site = _site(site)
    if roi_id is not None:
        _roi(roi_id)
    directory = f"{BASE_URL}/data/archive/{site}/ROI/"
    parser = _Links()
    parser.feed(html)
    assets: dict[str, dict] = {}
    pattern = re.compile(rf"^{re.escape(site)}_([A-Za-z]{{2,12}}_\d{{4}})_(.+)$")
    for href in parser.hrefs:
        url = urljoin(directory, href)
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc != urlsplit(BASE_URL).netloc:
            continue
        filename = unquote(parsed.path.rsplit("/", 1)[-1])
        if parsed.path != urlsplit(directory).path + filename or parsed.query or parsed.fragment:
            continue
        if not filename or filename.endswith(("~", ".bak", ".save", ".html")):
            continue
        match = pattern.fullmatch(filename)
        this_roi, suffix = (match.group(1), match.group(2)) if match else (None, "")
        if roi_id is not None and this_roi != roi_id:
            continue
        if suffix == "1day.csv":
            kind = "gcc_1day"
        elif suffix == "3day.csv":
            kind = "gcc_3day"
        elif suffix == "roistats.csv":
            kind = "roistats"
        elif suffix == "roi.csv":
            kind = "roi_definition"
        elif re.fullmatch(r"\d+\.tiff?", suffix, re.I):
            kind = "roi_mask"
        elif re.fullmatch(r"\d+_overlay\.png", suffix, re.I):
            kind = "roi_overlay"
        elif suffix in {"1day_transition_dates.csv", "3day_transition_dates.csv"}:
            kind = "transition_dates"
        elif suffix == "provisional_data.zip":
            kind = "provisional_zip"
        elif filename == f"{site}-midday.txt":
            kind = "midday_index"
        elif this_roi is not None:
            kind = "other"
        else:
            continue
        assets[url] = {
            "url": url, "filename": filename, "kind": kind,
            "site": site, "roi_id": this_roi, "source": NETWORK_SOURCE,
            "size_bytes": None,
        }
    return sorted(assets.values(), key=lambda x: x["filename"])


def image_asset(url: str, site: str) -> dict | None:
    """Normalize an actually listed RGB image; preserve camera-local time."""
    site = _site(site)
    absolute = urljoin(BASE_URL, url)
    parsed = urlsplit(absolute)
    filename = unquote(parsed.path.rsplit("/", 1)[-1])
    if parsed.scheme != "https" or parsed.netloc != urlsplit(BASE_URL).netloc:
        return None
    if not parsed.path.startswith(f"/data/archive/{site}/") or ".." in parsed.path:
        return None
    if not filename.startswith(site + "_") or filename.startswith(site + "_IR_"):
        return None
    match = _IMAGE_RE.search(filename)
    if not match:
        return None
    try:
        stamp = datetime(*(int(part) for part in match.groups()))
    except ValueError:
        return None
    return {
        "url": absolute, "filename": filename, "kind": "image",
        "site": site, "roi_id": None, "source": NETWORK_SOURCE,
        "date": stamp.date().isoformat(), "timestamp": stamp.isoformat(),
        "time_basis": "camera_local", "size_bytes": None,
    }


def _v2_file_identity(filename: str, product: str) -> tuple[str, str | None, str]:
    """Identical product labels for CMR and ORNL discovery backends."""
    roi_match = re.match(r"^.+_([A-Za-z]{2,12}_\d{4})_(.+)$", filename)
    roi_id = roi_match.group(1) if roi_match else None
    suffix = roi_match.group(2) if roi_match else ""
    if product == "imagery":
        kind = "image_archive" if filename.endswith(".tar.gz") else "archive_metadata"
    elif suffix in {"1day.csv", "3day.csv"}:
        kind = "gcc_" + suffix.removesuffix(".csv")
    elif suffix == "roistats.csv":
        kind = "roistats"
    elif suffix == "roi.csv":
        kind = "roi_definition"
    elif re.fullmatch(r"\d+\.tiff?", suffix, re.I):
        kind = "roi_mask"
    elif suffix.endswith("transition_dates.csv"):
        kind = "transition_dates"
    elif filename.endswith(("_meta.json", "_meta.txt")):
        kind = "site_metadata"
    else:
        kind = "other"
    if product == "imagery":
        site = re.sub(r"_\d{4}_\d{2}\.(?:tar\.gz|meta)$", "", filename)
    elif roi_id:
        site = filename.removesuffix(f"_{roi_id}_{suffix}")
    else:
        site = re.sub(r"_meta\.(?:txt|json)$", "", filename)
    return site, roi_id, kind


def _v2_time_bounds(filename: str, product: str, start: str | None,
                    end: str | None) -> tuple[str | None, str | None]:
    if product == "imagery":
        # ORNL labels imagery records with the entire release time range.
        month = re.search(r"_(\d{4})_(\d{2})\.(?:tar\.gz|meta)$", filename)
        if month:
            year, number = map(int, month.groups())
            start = date(year, number, 1).isoformat()
            end = date(year, number, monthrange(year, number)[1]).isoformat()
    return start, end


def _overlaps(asset: dict, interval: tuple[date, date] | None) -> bool:
    if interval and asset.get("time_start") and asset.get("time_end"):
        return not (asset["time_end"][:10] < interval[0].isoformat() or
                    asset["time_start"][:10] > interval[1].isoformat())
    return True  # Static metadata lacking temporal bounds is retained.


def ornl_asset(row: dict, product: str) -> dict:
    """Translate ORNL's own file-table record using its published DATAPOOL root."""
    filename, pathname = row["granule_name"], row["pathname"]
    expected = "/global_vegetation/" + ("PhenoCam_V2" if product == "phenology" else "Phenocam_Images_V2") + "/data/"
    if (not pathname.startswith(expected) or ".." in pathname or
            Path(filename).name != filename or "/" in filename or "\\" in filename):
        raise DiscoveryError("Unexpected ORNL v2 file path")
    site, roi_id, kind = _v2_file_identity(filename, product)
    start, end = _v2_time_bounds(filename, product, row.get("start_date"), row.get("end_date"))
    return {
        "url": ORNL_DATAPOOL + pathname.rstrip("/") + "/" + filename,
        "filename": filename, "site": site, "roi_id": roi_id, "kind": kind,
        "source": V2_SOURCE, "doi": V2_DOIS[product], "product": product,
        "granule_id": str(row.get("gr_id", "")), "size_bytes": None,
        "size_display": row.get("size"), "time_start": start, "time_end": end,
        "latitude": row.get("north_latitude") if product == "phenology" else None,
        "longitude": row.get("east_longitude") if product == "phenology" else None,
        "earthdata_login_required": True, "discovered_via": ORNL_FILES_URL,
    }


class PhenoCamClient:
    """Small requests client with retries and optional one-day metadata cache.

    No login is required for these discovery methods. ``cache_dir`` contains
    metadata only; image downloads and authentication belong to the downloader.
    """

    def __init__(self, cache_dir: str | Path | None = None, timeout: float = 30.0,
                 session: requests.Session | None = None, cache_ttl: float = 86400) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.timeout = timeout
        self.cache_ttl = cache_ttl
        self.session = session or requests.Session()
        if session is None:
            retry = Retry(total=2, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504),
                          allowed_methods=("GET", "HEAD"), respect_retry_after_header=True, raise_on_status=False)
            self.session.mount("https://", HTTPAdapter(max_retries=retry))
            self.session.headers.update({"User-Agent": "PhenoCam-GRiTS/0.1 (research data discovery)"})

    def _request(self, url: str, params: dict | None = None) -> requests.Response:
        try:
            response = self.session.get(url, params=params, timeout=(10, self.timeout))
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            status = f"HTTP {exc.response.status_code}" if exc.response is not None else type(exc).__name__
            hint = ""
            if status == "HTTP 429":
                wait = exc.response.headers.get("Retry-After", "")
                hint = f"。请求受限，建议等待 {wait} 秒后再试" if wait.isdecimal() else "。请求受限，请稍后再试"
            elif status == "HTTP 503":
                hint = "。服务暂时不可用，可稍后刷新或打开本地数据"
            if hint and url.startswith(BASE_URL + "/"):
                hint += "，也可单独查询 ORNL v3"
            raise DiscoveryError(f"{urlsplit(url).hostname} 元数据请求失败 ({status}){hint}") from exc

    def _json(self, url: str, params: dict | None = None, refresh: bool = False,
              *, snapshot_times: list[float] | None = None,
              pending: list[tuple[Path, dict]] | None = None) -> Any:
        key = sha256(json.dumps([url, params], sort_keys=True).encode()).hexdigest()
        path = self.cache_dir / f"{key}.json" if self.cache_dir else None
        if path and not refresh and path.is_file():
            try:
                stored = json.loads(path.read_text(encoding="utf-8"))
                if snapshot_times is not None:
                    snapshot_times.append(float(stored["fetched_unix"]))
                    return stored["data"]
                if time.time() - stored["fetched_unix"] < self.cache_ttl:
                    return stored["data"]
            except (OSError, ValueError, KeyError, TypeError):
                pass  # A corrupt cache must not masquerade as an empty catalogue.
        if snapshot_times is not None:
            raise DiscoveryError("本地站点目录不完整，请联网刷新")
        response = self._request(url, params)
        try:
            data = response.json()
        except ValueError as exc:
            raise DiscoveryError(f"Expected JSON metadata from {url}; received a non-JSON page") from exc
        if path:
            payload = {"fetched_unix": time.time(), "url": response.url, "data": data}
            if pending is None:
                self._write_cache(path, payload)
            elif not pending:
                pending.append((path, payload))
        return data

    @staticmethod
    def _write_cache(path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{time.time_ns()}.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    def _pages(self, url: str, params: dict | None = None, *, refresh: bool = False,
               max_records: int = 25000, snapshot_times: list[float] | None = None) -> list[dict]:
        rows: list[dict] = []
        seen: set[str] = set()
        origin = urlsplit(url).netloc
        pending = []
        for _ in range(300):
            if url in seen or urlsplit(url).netloc != origin or urlsplit(url).scheme != "https":
                raise DiscoveryError("Invalid or looping metadata pagination URL")
            seen.add(url)
            if not pending:
                offset = len(rows)  # Older caches may hold one file per page.
            data = self._json(url, params, refresh=refresh or bool(pending),
                              snapshot_times=snapshot_times, pending=pending)
            if isinstance(data, list):
                data = {"results": data}
            if not isinstance(data, dict) or not isinstance(data.get("results"), list):
                raise DiscoveryError("Unexpected paginated catalogue format")
            rows.extend(data["results"])
            if len(rows) > max_records:
                raise DiscoveryError("Catalogue exceeds configured metadata limit")
            next_url = data.get("next")
            if not next_url:
                # A failed later page must leave the last complete snapshot available.
                if pending:
                    path, payload = pending[0]
                    payload["data"] = rows[offset:]
                    self._write_cache(path, payload)
                return rows
            link = urlsplit(urljoin(url, next_url))
            # The Network sometimes emits same-host pagination links with an HTTP scheme.
            if link.netloc == origin and link.scheme == "http":
                link = link._replace(scheme="https")
            url, params = link.geturl(), None
        raise DiscoveryError("Catalogue pagination exceeded 300 pages")

    def list_sites(self, refresh: bool = False) -> list[dict]:
        rows = self._pages(f"{BASE_URL}/api/cameras/", {"limit": 1000}, refresh=refresh)
        return [normalize_site(row) for row in rows]

    def cached_sites(self) -> tuple[list[dict], str]:
        """Read all cached pages without mixing in live rows or refreshing timestamps."""
        timestamps = []
        rows = self._pages(f"{BASE_URL}/api/cameras/", {"limit": 1000}, snapshot_times=timestamps)
        fetched = datetime.fromtimestamp(min(timestamps), timezone.utc).isoformat()
        return [normalize_site(row) for row in rows], fetched

    def site_metadata(self, site: str, refresh: bool = False) -> dict:
        return normalize_site(self._json(f"{BASE_URL}/api/cameras/{_site(site)}/", refresh=refresh))

    def list_rois(self, site: str, refresh: bool = False) -> list[dict]:
        site = _site(site)
        rows = self._pages(f"{BASE_URL}/api/roilists/", {"sitename": site, "limit": 1000}, refresh=refresh)
        rois = []
        for row in rows:
            if row.get("site") != site:
                continue  # Some older server versions silently ignore filters.
            roi_id = row["roi_name"].removeprefix(site + "_")
            _roi(roi_id)
            rois.append({"roi_id": roi_id, "site": site,
                         "vegetation_type": row.get("roitype", ""),
                         "description": row.get("description", ""),
                         "date_first": row.get("first_date"), "date_last": row.get("last_date"),
                         "source": NETWORK_SOURCE, "raw": row})
        return rois

    def list_roi_assets(self, site: str, roi_id: str | None = None) -> list[dict]:
        site = _site(site)
        response = self._request(f"{BASE_URL}/data/archive/{site}/ROI/")
        return parse_roi_listing(response.text, site, roi_id)

    def midday_images(self, site: str, start: str | date, end: str | date, *,
                      step_days: int = 1, max_images: int = 366) -> list[dict]:
        """Select server-chosen RGB midday frames in an inclusive local-date range.

        The official API has no date filters. Fetch its site catalogue once,
        filter locally, then enforce a hard image count before any downloads.
        Days without images remain gaps; they are never synthesized.
        """
        site = _site(site)
        first, last = _dates(start, end)
        if step_days < 1 or max_images < 1:
            raise ValueError("step_days and max_images must be positive")
        rows = self._pages(f"{BASE_URL}/api/middayimages/{site}/")
        by_date: dict[str, dict] = {}
        for row in rows:
            asset = image_asset(row.get("imgpath", ""), site)
            if not asset:
                continue
            day = date.fromisoformat(asset["date"])
            if not (first <= day <= last) or (day - first).days % step_days:
                continue
            # Duplicate catalogue records are resolved to the frame nearest noon.
            previous = by_date.get(asset["date"])
            distance = lambda a: abs((datetime.fromisoformat(a["timestamp"]) -
                                     datetime.combine(day, datetime.min.time()).replace(hour=12)).total_seconds())
            if previous is None or distance(asset) < distance(previous):
                by_date[asset["date"]] = asset
        assets = sorted(by_date.values(), key=lambda a: a["timestamp"])
        if len(assets) > max_images:
            raise ValueError(f"Selection contains {len(assets)} images, above limit {max_images}; "
                             "shorten dates or increase step_days/max_images explicitly")
        return assets

    def daily_images(self, site: str, day: str | date, *, end: str | date | None = None,
                     step_days: int = 1, max_images: int = 200) -> list[dict]:
        """Read each selected month once. Keep the image cap per local day."""
        site = _site(site)
        first, last = _dates(day, day if end is None else end)
        if step_days < 1 or max_images < 1:
            raise ValueError("step_days and max_images must be positive")
        if (last - first).days > 30:
            raise ValueError("全部时次影像请按不超过 31 天的窗口查询；年度浏览请选择每日正午")
        selected = {(first + timedelta(days=i)).isoformat(): {} for i in range(0, (last - first).days + 1, step_days)}
        for month in sorted({day[:7] for day in selected}):
            data = self._json(f"{BASE_URL}/api/siteimagelist/{site}/{month.replace('-', '/')}/")
            if not isinstance(data, dict) or not isinstance(data.get("imagelist"), list):
                raise DiscoveryError("Unexpected monthly image catalogue format")
            for url in data["imagelist"]:
                asset = image_asset(url, site)
                if asset and asset["date"] in selected and asset["date"].startswith(month):
                    frames = selected[asset["date"]]
                    frames[asset["url"]] = asset
                    if len(frames) > max_images:
                        raise ValueError(f"Day contains {len(frames)} images, above limit {max_images}")
        return sorted((item for frames in selected.values() for item in frames.values()), key=lambda a: a["timestamp"])

    def query_v3_granules(self, product: str, site: str, start: str, end: str) -> dict:
        """Resolve v3 by DOI and select exact site files using CMR GranuleUR."""
        site = _site(site)
        interval = _dates(start, end)
        doi, prefix = V3_PRODUCTS[product]
        response = self._json(f"{CMR_URL}/collections.json", {"doi": doi, "page_size": 100})
        matches = [r for r in response["feed"]["entry"]
                   if r["short_name"] == f"{prefix}_{doi.rsplit('/', 1)[1]}"
                   and str(r["version_id"]) in {"3", "3.0"}]
        if len(matches) != 1:
            raise DiscoveryError(f"CMR 未能唯一确定 v3.0 归档 {doi}")
        concept = matches[0]["id"]
        collection = {"concept_id": concept, "doi": doi, "product": product, "version": "3"}
        params = {"collection_concept_id": concept, "granule_ur": f"*.{site}_*",
                  "options[granule_ur][pattern]": "true", "page_size": 500}
        assets = {}
        total = 0
        for page in range(1, 21):
            data = self._json(f"{CMR_URL}/granules.umm_json", {**params, "page_num": page})
            rows = data.get("items")
            if not isinstance(rows, list) or not isinstance(data.get("hits"), int):
                raise DiscoveryError("CMR v3.0 文件清单格式异常")
            if page > 1 and data["hits"] != hits:
                raise DiscoveryError("CMR 分页期间文件清单发生变更")
            hits = data["hits"]
            total += len(rows)
            for row in rows:
                umm = row["umm"]
                if not umm.get("GranuleUR", "").startswith(prefix + "."):
                    raise DiscoveryError("CMR 文件标识与所选 v3.0 产品不符")
                name = umm["GranuleUR"].removeprefix(prefix + ".")
                file_site, roi, kind = _v2_file_identity(name, product)
                if file_site != site or kind == "other":
                    continue
                times = umm.get("TemporalExtent", {}).get("RangeDateTime", {})
                first, last = _v2_time_bounds(name, product, times.get("BeginningDateTime"), times.get("EndingDateTime"))
                expected = f"/protected/global_vegetation/{prefix}/data/{name}"
                url = next((link["URL"] for link in umm.get("RelatedUrls", [])
                            if link.get("Type") == "GET DATA" and
                            link.get("URL") == f"https://data.ornldaac.earthdata.nasa.gov{expected}"), None)
                if not url:
                    raise DiscoveryError(f"CMR 缺少可信的 v3.0 数据链接：{name}")
                files = umm.get("DataGranule", {}).get("ArchiveAndDistributionInformation", [])
                info = files[0] if len(files) == 1 else {}
                checksum = info.get("Checksum", {})
                if (checksum.get("Algorithm") != "SHA-256" or
                        not re.fullmatch(r"[0-9a-fA-F]{64}", checksum.get("Value", "")) or
                        not isinstance(info.get("SizeInBytes"), int) or info["SizeInBytes"] <= 0):
                    raise DiscoveryError(f"CMR 缺少 v3.0 文件大小或 SHA-256：{name}")
                asset = {"filename": name, "url": url, "kind": kind, "roi_id": roi, "site": site,
                         "source": "ornl_phenocam_v3", "doi": doi, "collection_id": concept,
                         "granule_id": row["meta"]["concept-id"], "product": product,
                         "size_bytes": info["SizeInBytes"], "expected_sha256": checksum["Value"].lower(),
                         "time_start": first, "time_end": last, "earthdata_login_required": True}
                if _overlaps(asset, interval):
                    if name in assets:
                        raise DiscoveryError(f"CMR 重复的文件名：{name}")
                    assets[name] = asset
            if total == hits:
                break
            if not rows or total > hits:
                raise DiscoveryError("CMR v3.0 清单不完整")
        else:
            raise DiscoveryError("CMR 站点文件数超过分页上限")
        return {"source": "ornl_phenocam_v3", "product": product, "collections": [collection],
                "assets": list(assets.values()), "hits": len(assets), "truncated": False,
                "warnings": [], "discovery_backend": "cmr_umm", "queried_at": datetime.now(timezone.utc).isoformat()}

    def v2_collections(self, refresh: bool = False) -> list[dict]:
        collections = []
        for product, doi in V2_DOIS.items():
            data = self._json(f"{CMR_URL}/collections.json", {"doi": doi, "page_size": 100}, refresh=refresh)
            for row in data.get("feed", {}).get("entry", []):
                if str(row.get("version_id")) not in {"2", "2.0"}:
                    continue
                collections.append({"product": product, "doi": doi, "source": V2_SOURCE,
                                    "concept_id": row["id"], "short_name": row.get("short_name"),
                                    "title": row.get("dataset_id"), "version": row.get("version_id"),
                                    "time_start": row.get("time_start"), "time_end": row.get("time_end"),
                                    "links": row.get("links", []), "raw": row})
        return collections

    def _ornl_v2_files(self, product: str, site: str | None,
                       interval: tuple[date, date] | None, max_items: int) -> dict:
        """Use the same file-table API as the official ORNL dataset landing page.

        Its DataTables text-search parameter has changed across deployments, so
        cache the complete public metadata table and filter exact names locally.
        The imagery catalogue is about 19 MB; no actual image data is fetched.
        """
        dataset_id = 1674 if product == "phenology" else 1689
        data = self._json(ORNL_FILES_URL, {"ds_id": dataset_id})
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise DiscoveryError("Unexpected ORNL file-table metadata")
        if len(data["data"]) != int(data.get("recordsTotal", -1)):
            raise DiscoveryError("ORNL returned a partial file table; refusing an incomplete discovery result")
        assets = []
        for row in data["data"]:
            if site and not row.get("granule_name", "").startswith(site + "_"):
                continue
            asset = ornl_asset(row, product)
            if site and asset["site"] != site:
                continue
            if not _overlaps(asset, interval):
                continue
            assets.append(asset)
        return {"assets": assets[:max_items], "hits": len(assets),
                "truncated": len(assets) > max_items,
                "catalogue_records": data["recordsTotal"], "discovery_backend": "ornl_file_table"}

    def query_v2_granules(self, product: str = "phenology", site: str | None = None,
                          start: str | date | None = None, end: str | date | None = None,
                          max_items: int = 2000) -> dict:
        """Query exact DOI-resolved v2 collections; empty catalogues stay empty.

        CMR's producer-ID wildcard is only a candidate filter. A subsequent
        filename check enforces the full site prefix and avoids matching, e.g.,
        both ``duke`` and ``dukehw``. Metadata queries never request credentials.
        """
        if product not in V2_DOIS:
            raise ValueError("product must be phenology or imagery")
        if max_items < 1 or max_items > 10000:
            raise ValueError("max_items must be between 1 and 10000")
        if site is not None:
            site = _site(site)
        if (start is None) != (end is None):
            raise ValueError("Supply both start and end or neither")
        interval = _dates(start, end) if start is not None and end is not None else None
        warnings = []
        try:
            collections = [c for c in self.v2_collections() if c["product"] == product]
        except DiscoveryError as exc:
            collections = []
            warnings.append(f"CMR collection discovery unavailable: {exc}")
        assets = {}
        hits = 0
        seen_count = 0
        truncated = False
        for collection in collections:
            params: dict[str, Any] = {"collection_concept_id": collection["concept_id"],
                                      "page_size": min(max_items, 1000), "page_num": 1}
            if site:
                params.update({"producer_granule_id": f"*{site}*", "options[producer_granule_id][pattern]": "true"})
            # Filter locally after discovery: a server temporal filter can
            # exclude static site metadata and ROI masks with no time fields.
            while True:
                try:
                    response = self._request(f"{CMR_URL}/granules.json", params)
                    data = response.json()
                except (ValueError, DiscoveryError) as exc:
                    warnings.append(f"CMR granule discovery unavailable: {exc}")
                    # Discard incomplete CMR output; a full ORNL catalogue is
                    # needed to claim a complete selection after a page fails.
                    assets.clear()
                    hits = 0
                    break
                rows = data.get("feed", {}).get("entry", [])
                if params["page_num"] == 1:
                    hits += int(response.headers.get("CMR-Hits", len(rows)))
                for row in rows:
                    if seen_count >= max_items:
                        truncated = True
                        break
                    seen_count += 1
                    for link in row.get("links", []):
                        url = link.get("href", "")
                        parsed = urlsplit(url)
                        filename = unquote(parsed.path.rsplit("/", 1)[-1])
                        if parsed.scheme != "https" or not link.get("rel", "").endswith("/data#") or link.get("inherited"):
                            continue
                        if not filename or not re.search(r"\.(?:csv|txt|json|zip|tar|tgz|gz|tif|tiff|png|jpg|jpeg|meta)$", filename, re.I):
                            continue
                        if site and not (filename.lower().startswith(site.lower() + "_") or
                                         filename.lower().startswith(site.lower() + ".") or
                                         f"/{site.lower()}/" in parsed.path.lower()):
                            continue
                        file_site, file_roi, file_kind = _v2_file_identity(filename, product)
                        if site and file_site.lower() != site.lower():
                            continue
                        file_start, file_end = _v2_time_bounds(filename, product, row.get("time_start"), row.get("time_end"))
                        asset = {"url": url, "filename": filename,
                                       "kind": file_kind, "site": file_site,
                                       "roi_id": file_roi, "source": V2_SOURCE,
                                       "doi": collection["doi"], "collection_id": collection["concept_id"],
                                       "granule_id": row.get("id"), "size_bytes": None,
                                       "time_start": file_start, "time_end": file_end,
                                       "earthdata_login_required": True}
                        if _overlaps(asset, interval):
                            assets[url] = asset
                if seen_count >= max_items:
                    truncated = hits > seen_count
                    break
                if len(rows) < params["page_size"]:
                    break
                params["page_num"] += 1
        discovery_backend = "cmr"
        if not assets:
            try:
                fallback = self._ornl_v2_files(product, site, interval, max_items)
                assets = {a["url"]: a for a in fallback["assets"]}
                hits, truncated = fallback["hits"], fallback["truncated"]
                discovery_backend = fallback["discovery_backend"]
                warnings.append("CMR did not provide file links; queried the official ORNL dataset file table instead.")
                if product == "imagery" and assets:
                    warnings.append("Frozen v2 images are monthly .tar.gz archives, potentially multiple GB per month; "
                                    "the selected day range does not reduce archive download size.")
            except DiscoveryError as exc:
                raise DiscoveryError(f"ORNL file-table fallback failed: {exc}") from exc
        if not collections:
            warnings.append("CMR did not resolve the frozen v2 DOI collection.")
        if not hits:
            warnings.append("No v2 files matched this query. "
                            "Use the DOI landing page for archive access; provisional network files are a separate product.")
        elif not assets:
            warnings.append("CMR matched metadata but supplied no downloadable file links for the selected site.")
        if truncated:
            warnings.append(f"CMR results exceeded the {max_items}-granule cap; narrow the query before downloading.")
        return {"source": V2_SOURCE, "product": product, "collections": collections,
                "assets": list(assets.values()), "hits": hits, "truncated": truncated,
                "warnings": warnings, "discovery_backend": discovery_backend,
                "queried_at": datetime.now(timezone.utc).isoformat()}
