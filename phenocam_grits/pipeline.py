"""Persistent plans, serial download jobs, local processing and evidence records."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
import csv
import json
from pathlib import Path
import threading
import uuid

from .annotations import AnnotationStore, validate_annotation
from .client import DiscoveryError, PhenoCamClient
from .downloads import Downloader, atomic_json, extract_images, image_timestamp, safe_name, sha256, utc_now
from .processing import load_series, detect_candidates
from .reviews import MAX_AUDIT_SPAN_DAYS, METHOD, ReviewStore, audit_reviews
from .samples import build_site_year_candidates, candidate_rows_to_csv
from .storage import load_manifest, save_manifest, site_dir


SOURCES = {"network", "ornl_v2", "ornl_v3"}
PRODUCT_KINDS = {
    "gcc_1day": {"gcc_1day"}, "gcc_3day": {"gcc_3day"}, "roistats": {"roistats"},
    "roi": {"roi_definition", "roi_mask", "roi_overlay"}, "transition_dates": {"transition_dates"},
}


def _public_metadata(row):
    """Keep normalized fields without forwarding the upstream contact record."""
    return {key: value for key, value in row.items() if key != "raw"}


class Pipeline:
    def __init__(self, root, client=None):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.client = client or PhenoCamClient(cache_dir=self.root / "cache")
        self.annotations = AnnotationStore(self.root / "annotations")
        self.reviews = ReviewStore(self.root / "reviews")
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="phenocam")
        self.lock = threading.RLock()
        self.jobs = {}
        self.queries = {}
        self.stations = {}

    @staticmethod
    def parameters(params):
        site = safe_name(params.get("site", ""))
        source = params.get("source", "network")
        if source not in SOURCES:
            raise ValueError("未知数据源")
        start = date.fromisoformat(params.get("start_date", "2018-09-01"))
        end = date.fromisoformat(params.get("end_date", "2018-10-31"))
        if start > end:
            raise ValueError("开始日期不能晚于结束日期")
        if source == "ornl_v2" and (start < date(2000, 1, 1) or end > date(2018, 12, 31)):
            raise ValueError("冻结 v2.0 的查询日期必须在 2000—2018 年之间")
        if source == "ornl_v3" and (start < date(2000, 1, 1) or end > date(2023, 12, 31)):
            raise ValueError("冻结 v3.0 的查询日期必须在 2000—2023 年之间")
        roi = str(params.get("roi") or "")
        if roi:
            safe_name(roi)
        return site, source, start.isoformat(), end.isoformat(), roi

    def catalog(self, refresh=False):
        snapshot = {}
        try:
            sites = self.client.list_sites(refresh=refresh)
            self.stations = {s["site"]: s for s in sites}
        except DiscoveryError as error:
            self.stations = {}
            try:
                sites, fetched = self.client.cached_sites()
            except (DiscoveryError, KeyError, ValueError, TypeError, OSError, OverflowError):
                raise error
            snapshot = {"cached": True, "stale": True, "fetched_at": fetched, "warning": str(error)}
        return {"sites": [{**_public_metadata(s), "lat": s.get("latitude"), "lon": s.get("longitude"),
                           "veg_type": s.get("vegetation_type"), "start_date": s.get("date_first"),
                           "end_date": s.get("date_last")} for s in sites],
                "source": "PhenoCam Network 站点目录", **snapshot}

    def samples(self, params):
        rows = build_site_year_candidates(self.client.list_sites(), start_year=int(params.get("start_year", 2018)),
                                          end_year=int(params.get("end_year", 2023)), crop_filter=params.get("crop", "wheat,maize"))
        result = {"samples": rows, "count": len(rows), "site_count": len({r["site"] for r in rows}),
                  "source": "network", "created_at": utc_now(),
                  "warning": "候选来自当前农业站点元数据。请另行核实当季作物、照片连续性、卫星覆盖和地面田块范围。"}
        atomic_json(self.root / "samples" / "latest_candidates.json", result)
        (self.root / "samples" / "latest_candidates.csv").write_text(candidate_rows_to_csv(rows), encoding="utf-8-sig")
        return result

    def manifest(self, source, site):
        return load_manifest(site_dir(self.root, source, site))

    def migrate(self, source, site, apply=False):
        base = site_dir(self.root, source, site)
        if not (base / "manifest.json").is_file():
            raise ValueError("找不到指定来源和站点的清单")
        with self.lock:
            if any(job["status"] in {"queued", "running"} for job in self.jobs.values()):
                raise ValueError("请等待当前下载完成后再迁移")
            manifest = load_manifest(base, verify=True)
            needs_upgrade = manifest.get("schema_version") != 2
            backup = save_manifest(base, manifest) if apply and needs_upgrade else None
        return {"source": source, "site": site, "verified": len(manifest["files"]) + len(manifest["images"]),
                "upgrade_needed": needs_upgrade, "applied": bool(backup), "backup": backup}

    def local_sites(self):
        # File names only. Never return an absolute workstation path in the catalogue.
        return [{"source": src, "site": p.parent.name}
                for src in sorted(SOURCES)
                for p in sorted((self.root / src).glob("*/manifest.json"))
                if p.is_file() and p.resolve() == p]

    def _evidence(self, source, site, filename):
        if source not in SOURCES:
            raise ValueError("未知数据源")
        manifest = self.manifest(source, safe_name(site))
        name = Path(str(filename).split("?")[0]).name
        entry = manifest["files"].get(name) or manifest.get("images", {}).get(name)
        if not entry or not image_timestamp(name) or not Path(entry["path"]).is_file():
            raise ValueError("逐图判读需要当前来源和站点的已下载影像")
        if sha256(entry["path"]) != entry.get("sha256"):
            raise ValueError("影像与下载校验记录不一致，请重新下载后判读")
        return entry

    def _review_data(self, params, verify_files=False):
        site, source, start, end, roi = self.parameters(params)
        season = safe_name(params.get("season_id") or "season_1")
        manifest = self.manifest(source, site)
        images = []
        for entry in [*manifest["files"].values(), *manifest.get("images", {}).values()]:
            stamp = image_timestamp(entry["filename"])
            if stamp and start <= stamp[:10] <= end and Path(entry["path"]).is_file():
                images.append({**entry, "sha256": sha256(entry["path"]) if verify_files else entry.get("sha256")})
        reviews = self.reviews.list(site=site, roi=roi, source=source, season_id=season, start_date=start, end_date=end)
        return {"reviews": reviews, "review_audit": audit_reviews(images, reviews, start, end)}

    def save_review(self, record):
        record = dict(record)
        record["source"] = record.get("source", "network")
        entry = self._evidence(record["source"], record.get("site", ""), record.get("filename", ""))
        return {"review": self.reviews.save(record, entry)}

    def list_reviews(self, params, *, verify_files=False):
        return self._review_data(params, verify_files=verify_files)

    def query(self, params):
        site, source, start, end, roi = self.parameters(params)
        warnings = []
        if source == "network":
            assets = self.client.list_roi_assets(site)
            metadata = self.stations.get(site) or {"site": site, "source": source}
            try:
                if site not in self.stations:
                    metadata = self.client.site_metadata(site)
                rois = [{**r, "id": r["roi_id"], "veg_type": r.get("vegetation_type")} for r in self.client.list_rois(site)]
            except DiscoveryError as error:
                ids = sorted({a["roi_id"] for a in assets if a.get("roi_id")})
                if not ids:
                    raise
                rois = [{"id": key, "roi_id": key, "veg_type": key.split("_")[0]} for key in ids]
                warnings.append(f"{error}。ROI 编号来自本站公开文件目录，附加说明可能不全。")
            warnings.append("Network 产品会更新；绿度 CSV 按完整时间范围下载，日期仅用于本地筛选。")
            collections = []
        else:
            discover = self.client.query_v3_granules if source == "ornl_v3" else self.client.query_v2_granules
            result = discover(product="phenology", site=site, start=start, end=end)
            assets = result["assets"]
            warnings.extend(result.get("warnings", []))
            collections = result.get("collections", [])
            if result.get("truncated"):
                raise ValueError("归档元数据超过查询上限，请缩小范围")
            # Keep the ROI identity tied to the selected archive version.
            ids = sorted({a.get("roi_id") for a in assets if a.get("roi_id")})
            rois = [{"id": key, "roi_id": key, "veg_type": key.split("_")[0]} for key in ids]
            metadata = {"site": site, "source": source}
            for field in ("latitude", "longitude"):
                value = next((a[field] for a in assets if a.get(field) is not None), None)
                if value is not None:
                    metadata[field] = value
            if source == "ornl_v2":
                warnings.append("ORNL 已限制 v2.0 文件访问。建议单独查询 v3.0，版本不会自动替换。")
            warnings.append("ROI 和文件以当前归档版本为准。地图上的实时站点信息仅供定位。")
        result = {"site": site, "source": source, "start_date": start, "end_date": end,
                  "metadata": _public_metadata(metadata), "rois": [_public_metadata(r) for r in rois],
                  "assets": assets, "warnings": warnings,
                  "collections": [_public_metadata(c) for c in collections], "queried_at": utc_now()}
        self.queries[(site, source, start, end)] = result
        atomic_json(self.root / "queries" / f"{source}_{site}.json", result)
        return result

    def plan(self, params):
        site, source, start, end, roi = self.parameters(params)
        products = list(dict.fromkeys(params.get("products", ["gcc_1day", "roi"])))
        if not products or any(p not in {*PRODUCT_KINDS, "images"} for p in products):
            raise ValueError("请选择有效的下载产品")
        mode = params.get("image_mode", "midday")
        step = int(params.get("image_step_days", 1))
        if mode not in {"midday", "all"} or not 1 <= step <= 366:
            raise ValueError("影像模式或采样间隔无效")
        query = self.queries.get((site, source, start, end)) or self.query(params)
        kinds = set().union(*(PRODUCT_KINDS[p] for p in products if p in PRODUCT_KINDS))
        assets = [a for a in query["assets"] if a.get("kind") in kinds and
                  (not roi or not a.get("roi_id") or a["roi_id"] == roi)]
        if source != "network":
            assets.extend(a for a in query["assets"] if a.get("kind") == "site_metadata")
        warnings = list(query.get("warnings", []))
        if "images" in products:
            if source == "network" and mode == "midday":
                assets.extend(self.client.midday_images(site, start, end, step_days=step, max_images=732))
            elif source == "network":
                assets.extend(self.client.daily_images(site, start, end=end, step_days=step, max_images=200))
            else:
                discover = self.client.query_v3_granules if source == "ornl_v3" else self.client.query_v2_granules
                imagery = discover(product="imagery", site=site, start=start, end=end)
                if imagery.get("truncated"):
                    raise ValueError("影像目录超过上限，请缩小日期范围")
                assets.extend(imagery["assets"])
                warnings.extend(imagery.get("warnings", []))
                warnings.append("归档照片按整月下载，缩短到同一月内的几天不会减少下载量。")
        by_name = {}
        seen = set()
        for asset in assets:
            name = safe_name(asset["filename"])
            if asset["url"] in seen:
                continue
            if name in by_name:
                raise ValueError("不同 URL 出现同名文件，需核查数据版本")
            seen.add(asset["url"])
            by_name[name] = {**asset, "filename": name}
        files = list(by_name.values())
        if not files:
            raise ValueError("未发现可下载文件。请检查 ROI、日期及数据源。" + " ".join(warnings))
        missing = [p for p in products if p != "images" and not any(f.get("kind") in PRODUCT_KINDS[p] for f in files)]
        if "images" in products and not any(f["filename"].lower().endswith((".jpg", ".jpeg", ".tar.gz")) for f in files):
            missing.append("images")
        if missing:
            warnings.append("以下所选产品未发现文件：" + ", ".join(missing))
        result = {"plan_id": uuid.uuid4().hex[:12], "created_at": utc_now(), "site": site, "source": source,
                  "roi": roi, "start_date": start, "end_date": end, "products": products, "image_mode": mode,
                  "image_step_days": step, "files": files, "warnings": warnings, "metadata": query["metadata"],
                  "known_size_bytes": sum(f.get("size_bytes") or 0 for f in files),
                  "unknown_size_count": sum(f.get("size_bytes") is None for f in files),
                  "destination": f"{source}/{site}", "file_count": len(files)}
        atomic_json(self.root / "plans" / f"{result['plan_id']}.json", result)
        return result

    def read_plan(self, plan_id):
        plan = json.loads((self.root / "plans" / f"{safe_name(plan_id)}.json").read_text(encoding="utf-8"))
        self.parameters(plan)
        if plan.get("plan_id") != plan_id or not plan.get("files"):
            raise ValueError("下载清单为空或编号不匹配")
        for entry in plan["files"]:
            safe_name(entry["filename"])
        return plan

    def start_download(self, plan_id):
        plan = self.read_plan(plan_id)
        with self.lock:
            for job in self.jobs.values():
                if job["plan_id"] == plan_id and job["status"] in {"queued", "running"}:
                    return dict(job)
            job_id = uuid.uuid4().hex[:12]
            job = {"job_id": job_id, "plan_id": plan_id, "status": "queued", "done": 0,
                   "total": len(plan["files"]), "progress": 0, "errors": [], "created_at": utc_now(),
                   "reused_files": 0, "downloaded_bytes": 0, "extracted_images": 0, "reused_images": 0}
            self.jobs[job_id] = job
            self.executor.submit(self._download, job_id, plan)
            return dict(job)

    def job(self, job_id):
        with self.lock:
            if job_id in self.jobs:
                return dict(self.jobs[job_id])
        saved = json.loads((self.root / "jobs" / f"{safe_name(job_id)}.json").read_text(encoding="utf-8"))
        if saved["status"] in {"queued", "running"}:
            saved["status"] = "interrupted"
        return saved

    def _download(self, job_id, plan):
        job = self.jobs[job_id]
        job["status"] = "running"
        def progress(received, total):
            job.update({"bytes_received": received, "bytes_total": total})
        try:
            dest = site_dir(self.root, plan["source"], plan["site"])
            manifest = load_manifest(dest)
            downloader = Downloader()
            for asset in plan["files"]:
                name = asset["filename"]
                job.update({"current_file": name, "bytes_received": 0, "bytes_total": None})
                try:
                    previous = manifest["files"].get(name)
                    # Network time series change; a newly approved plan refreshes them.
                    if (plan["source"] == "network" and asset.get("kind") != "image"
                            and previous and previous.get("plan_id") != plan["plan_id"]):
                        previous = None
                    target = dest / "raw" / name
                    if target.resolve() != target:
                        raise ValueError("下载目标不能重定向")
                    receipt = downloader.fetch(asset, target, previous, progress)
                    if receipt["reused"]:
                        job["reused_files"] += 1
                    else:
                        job["downloaded_bytes"] += receipt["size_bytes"]
                    # Reuse is a job statistic. Preserve the receipt of the original transfer.
                    if not receipt["reused"] or manifest.get("schema_version") != 2:
                        receipt.update({"source": plan["source"], "plan_id": plan["plan_id"]})
                        manifest["files"][name] = receipt
                        save_manifest(dest, manifest)
                    if name.lower().endswith(".tar.gz"):
                        if (dest / "images").resolve() != dest / "images":
                            raise ValueError("解压目录不能重定向")
                        extracted = extract_images(receipt["path"], dest / "images", plan["start_date"], plan["end_date"],
                                                   plan["site"], plan["image_mode"], plan["image_step_days"],
                                                   previous=manifest["images"], archive_sha256=receipt["sha256"])
                        for entry in extracted:
                            job["reused_images" if entry["reused"] else "extracted_images"] += 1
                            if not entry["reused"]:
                                manifest["images"][entry["filename"]] = {**entry, "source": plan["source"], "url": asset["url"]}
                        if any(not entry["reused"] for entry in extracted):
                            save_manifest(dest, manifest)
                except Exception as exc:
                    job["errors"].append({"filename": name, "message": str(exc)[:1000]})
                    if isinstance(exc, PermissionError):
                        # An expired login should not trigger further protected requests.
                        job["done"] += 1
                        job["progress"] = job["done"] / job["total"]
                        break
                job["done"] += 1
                job["progress"] = job["done"] / job["total"]
                atomic_json(self.root / "jobs" / f"{job_id}.json", job)
            job["status"] = "partial" if job["errors"] else "completed"
        except Exception as exc:
            job["status"] = "failed"
            job["errors"].append({"message": str(exc)[:1000]})
        finally:
            job["finished_at"] = utc_now()
            atomic_json(self.root / "jobs" / f"{job_id}.json", job)

    def local(self, params, *, for_export=False):
        site, source, start, end, roi = self.parameters(params)
        manifest = self.manifest(source, site)
        files = list(manifest["files"].values())
        images = []
        for entry in [*files, *manifest.get("images", {}).values()]:
            stamp = image_timestamp(entry["filename"])
            if stamp and start <= stamp[:10] <= end and Path(entry["path"]).is_file():
                images.append({**entry, "date": stamp[:10], "timestamp": stamp})
        images.sort(key=lambda item: item["timestamp"])
        priority = {"gcc_1day": 0, "gcc_3day": 1, "roistats": 2}
        eligible = [f for f in files if f.get("kind") in priority and (not roi or f.get("roi_id") == roi)]
        eligible.sort(key=lambda f: (priority[f["kind"]], f["filename"]))
        # Use one product per ROI. A historical ROI can be empty in the requested window.
        tables = {}
        for entry in eligible:
            key = entry.get("roi_id") or ""
            if key not in tables:
                tables[key] = entry
            elif tables[key]["kind"] == entry["kind"]:
                raise ValueError(f"{key} 有多份同类绿度表，请核对站点清单。")
        series, chosen, warnings = [], None, []
        active = []
        for key, entry in tables.items():
            path = Path(entry["path"])
            # Legacy files without a recorded hash can only be previewed.
            if not path.is_file() or ((for_export or entry.get("sha256")) and sha256(path) != entry.get("sha256")):
                raise ValueError(f"绿度文件缺失或与清单校验值不一致：{entry['filename']}")
            if not entry.get("sha256"):
                warnings.append(f"缺少校验值，仅供预览：{entry['filename']}")
            rows = load_series(path, start_date=start, end_date=end, unique_dates=entry["kind"] == "gcc_1day")
            if any(row["qc_usable"] for row in rows):
                active.append(key)
                chosen, series = entry, rows
                if not for_export:
                    break
            elif chosen is None or (rows and not series):
                chosen, series = entry, rows
        if for_export and not roi and len(tables) > 1 and len(active) != 1:
            options = ", ".join(active or tables)
            raise ValueError(f"无法唯一确定 ROI，请用 --roi 指定 {options} 之一，或用 timeline 查看覆盖。")
        if chosen and not roi:
            roi = chosen.get("roi_id") or ""
            warnings.append("未指定 ROI，当前曲线使用 " + roi)
        if chosen and not active:
            warnings.append("所选时段没有通过可用质控条件的绿度记录。")
        result = {"site": site, "source": source, "roi": roi, "images": images, "series": series,
                  "candidates": detect_candidates(series), "series_file": chosen, "warnings": warnings}
        if for_export:
            return result

        roi_assets = []
        roi_definitions = []
        for entry in files:
            if entry.get("kind") in PRODUCT_KINDS["roi"] and (not roi or entry.get("roi_id") == roi) and Path(entry["path"]).is_file():
                roi_assets.append(entry)
                if entry.get("kind") == "roi_definition":
                    with Path(entry["path"]).open(encoding="utf-8-sig", newline="") as stream:
                        for row in csv.DictReader(line for line in stream if line.strip() and not line.lstrip().startswith("#")):
                            definition = {str(k).strip(): str(v).strip() for k, v in row.items() if k is not None}
                            definition["roi_id"] = entry.get("roi_id")
                            roi_definitions.append(definition)
        if (date.fromisoformat(end) - date.fromisoformat(start)).days > MAX_AUDIT_SPAN_DAYS:
            warnings.append("时间跨度超过逐日审计范围，请按季查看照片判读。")
            review_data = {"reviews": [], "review_audit": None}
        else:
            review_data = self._review_data({**params, "roi": roi})
        return {**result, **review_data, "files": files, "roi_assets": roi_assets, "roi_definitions": roi_definitions,
                "labels": [r for r in self.annotations.list(site=site, roi=roi or None) if r.get("source", "network") == source],
                "data_root": str(self.root)}

    def process(self, params):
        """One explicit export per run. Browsing local data is read-only."""
        result = self.local(params, for_export=True)
        site, source, start, end, _ = self.parameters(params)
        roi = safe_name(result["roi"] or "unspecified")
        out = self.root / "exports" / source / site / roi / f"{start}_{end}" / uuid.uuid4().hex[:12]
        if out.resolve() != out:
            raise ValueError("导出目录不能重定向")
        chosen = result["series_file"]
        out.mkdir(parents=True, exist_ok=False)
        rows = result["series"]
        with (out / "greenness.csv").open("x", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]) if rows else ["date", "gcc"])
            writer.writeheader()
            writer.writerows(rows)
        atomic_json(out / "candidates.json", {"candidates": result["candidates"]})
        usable = sum(row["qc_usable"] for row in rows)
        summary = {"site": site, "source": source, "roi": roi, "start_date": start, "end_date": end,
                   "created_at": utc_now(), "rows": len(rows), "usable_rows": usable, "images": len(result["images"]),
                   "status": "ok" if usable else "empty" if chosen else "no_series_file",
                   "input": chosen["filename"] if chosen else None, "input_sha256": chosen["sha256"] if chosen else None}
        atomic_json(out / "run.json", summary)
        return {**result, "export": {**summary, "directory": str(out)}}

    def save_label(self, record):
        record = validate_annotation(record)
        source = record.get("source", "network")
        record["source"] = source
        if source not in SOURCES:
            raise ValueError("未知数据源")
        site = safe_name(record.get("site", ""))
        manifest = self.manifest(source, site)
        evidence = {}
        for field in ("before_image", "after_image"):
            value = record.get(field)
            if not value:
                continue
            # Accept only images recorded in this site manifest.
            name = Path(str(value).split("?")[0]).name
            entry = manifest["files"].get(name) or manifest.get("images", {}).get(name)
            if not entry or not Path(entry["path"]).is_file() or not image_timestamp(name):
                raise ValueError("标注证据必须是当前来源和站点已下载的影像")
            if sha256(entry["path"]) != entry.get("sha256"):
                raise ValueError("证据影像已改变，与下载记录的校验值不一致，请重新下载后标注")
            expected = record.get("last_unharvested" if field == "before_image" else "first_harvested")
            if expected and image_timestamp(name)[:10] != expected:
                raise ValueError("证据影像日期与标注边界日期不一致")
            record[field] = name
            evidence[field] = entry
        record["provenance"] = {"source": source, "evidence": evidence, "time_basis": "site local standard time",
                                "interpretation": "manual visual; GCC candidates are not harvest dates"}
        if len(evidence) == 2 and image_timestamp(record["before_image"]) >= image_timestamp(record["after_image"]):
            raise ValueError("未收获证据的拍摄时间必须早于已收获证据")
        if record.get("reference_method") == METHOD:
            issues = []
            if len(evidence) == 2 and record.get("last_unharvested") and record.get("first_harvested"):
                review_data = self._review_data({**record, "start_date": record["last_unharvested"],
                                                "end_date": record["first_harvested"]}, verify_files=True)
                audit = review_data["review_audit"]
                valid_ids = set(audit["valid_review_ids"])
                reviewed = {r["filename"]: r for r in review_data["reviews"] if r["id"] in valid_ids}
                for field, expected in (("before_image", "standing_crop"), ("after_image", "post_harvest_bare")):
                    review = reviewed.get(record[field])
                    if not review or review["state"] != expected:
                        issues.append("边界影像尚未标为 " + expected)
                for key, message in (("missing_days", "边界之间有未下载日期"), ("unreviewed_days", "边界之间有未判读日期"),
                                     ("unclear_days", "边界之间有不可判读日期"), ("stale_review_images", "存在影像已变更的旧判读")):
                    if audit[key]:
                        issues.append(message)
                before_stamp = image_timestamp(record["before_image"])
                earlier_bare = [r for r in reviewed.values() if r["state"] == "post_harvest_bare"
                                and r["timestamp"] > before_stamp and r["date"] < record["first_harvested"]]
                if earlier_bare:
                    issues.append("所选首次收后日期之前已判读到裸地，请选取更早证据")
                record["provenance"]["daily_review_audit"] = audit
                record["provenance"]["review_ids"] = [r["id"] for r in reviewed.values()]
            else:
                issues.append("尚未形成完整的收获前后证据边界")
            record["reference_quality_issues"] = issues
            record["reference_quality"] = "daily_evidence_complete" if not issues else "needs_review"
            record["provenance"]["review_check_scope"] = "at least one usable local image per day between selected bounds; not full upstream archive completeness"
            if record["status"] == "confirmed" and issues:
                raise ValueError("暂不能确认参考日期：" + "；".join(issues) + "。可先保存为待复核。")
        return self.annotations.save(record)
