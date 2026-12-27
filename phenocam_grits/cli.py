from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def default_data_root():
    return os.environ.get("PHENOCAM_DATA_ROOT") or str(Path.home() / "phenocam-grits-data")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="phenocam-grits", description="PhenoCam station data, daily time series and photo evidence")
    parser.add_argument("--data-root", default=default_data_root(), help="Data folder (default: PHENOCAM_DATA_ROOT or ~/phenocam-grits-data)")
    from . import __version__
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    cat = sub.add_parser("catalog", help="List PhenoCam Network sites")
    cat.add_argument("--agriculture", action="store_true")
    cat.add_argument("--search", default="")
    cat.add_argument("--refresh", action="store_true")
    samples = sub.add_parser("samples", help="List candidate site-years from site metadata")
    samples.add_argument("--start-year", type=int, default=2018)
    samples.add_argument("--end-year", type=int, default=2023)
    samples.add_argument("--crop", default="wheat,maize")
    for name, purpose in {
        "query": "Find products for a station and date range",
        "plan": "Preview a download and save a plan ID",
        "process": "Export one ROI's greenness series and review candidates",
        "timeline": "Export daily and monthly coverage for all local ROIs or a single ROI",
        "audit": "Check photo evidence and review gaps for one season",
    }.items():
        cmd = sub.add_parser(name, help=purpose, description=purpose)
        cmd.add_argument("--site", required=True)
        cmd.add_argument("--source", choices=["network", "ornl_v2", "ornl_v3"], default="network")
        cmd.add_argument("--start-date", required=name in {"timeline", "audit"}, default="2018-09-01")
        cmd.add_argument("--end-date", required=name in {"timeline", "audit"}, default="2018-10-31")
        cmd.add_argument("--roi", required=name == "audit", default="", help="Region ID, e.g. AG_1000")
        if name == "audit":
            cmd.add_argument("--season-id", default="season_1")
        if name == "plan":
            cmd.add_argument("--products", nargs="+", default=["gcc_1day", "roi", "images"])
            cmd.add_argument("--image-mode", choices=["midday", "all"], default="midday")
            cmd.add_argument("--image-step-days", type=int, default=1)
    download = sub.add_parser("download", help="Run a saved plan or retry it")
    download.add_argument("plan_id")
    review = sub.add_parser("review", help="Save a visual review of a local photograph")
    review.add_argument("json_file", type=Path)
    annotation = sub.add_parser("annotate", help="Verify evidence and import one JSON annotation")
    annotation.add_argument("json_file", type=Path)
    export = sub.add_parser("export-labels", help="Export shareable label fields as CSV")
    export.add_argument("--private", action="store_true", help="Include reviewer, notes and provenance for local use")
    export.add_argument("--site")
    export.add_argument("--roi")
    export.add_argument("--year", type=int)
    export.add_argument("--source", choices=["network", "ornl_v2", "ornl_v3"])
    migrate = sub.add_parser("migrate", help="Check an older manifest, preview by default")
    migrate.add_argument("--site", required=True)
    migrate.add_argument("--source", choices=["network", "ornl_v2", "ornl_v3"], required=True)
    migrate.add_argument("--apply", action="store_true", help="Back up the manifest and write relative paths")
    sub.add_parser("local-sites", help="List local stations offline")
    sub.add_parser("login", help="Sign in via the optional earthaccess package")
    args = parser.parse_args(argv)
    app = None
    try:
        if args.command == "login":
            try:
                import earthaccess
            except ImportError:
                raise ValueError('请先安装可选认证依赖：uv pip install -e ".[earthdata]"')
            try:
                auth = earthaccess.login(strategy="interactive", persist=True)
            except Exception:
                raise RuntimeError("Earthdata 登录失败，请在终端检查账户及网络。") from None
            if not auth.authenticated:
                raise RuntimeError("Earthdata 未通过认证。")
            print("Earthdata 登录已完成；凭据由 earthaccess 管理。")
            return
        from .pipeline import Pipeline
        app = Pipeline(args.data_root)
        if args.command == "catalog":
            data = app.catalog(refresh=args.refresh)
            sites = data["sites"]
            if args.agriculture:
                sites = [s for s in sites if "AG" in (str(s.get("vegetation_type", "")) + "," + str(s.get("secondary_vegetation_type", "")))]
            if args.search:
                sites = [s for s in sites if args.search.lower() in json.dumps(s, ensure_ascii=False).lower()]
            emit({**data, "sites": sites, "count": len(sites)})
        elif args.command == "samples":
            emit(app.samples(vars(args)))
        elif args.command == "query":
            emit(app.query(vars(args)))
        elif args.command == "plan":
            emit(app.plan(vars(args)))
        elif args.command == "timeline":
            from .timeline import export_timeline
            emit(export_timeline(app, vars(args)))
        elif args.command == "audit":
            audit = app.list_reviews(vars(args), verify_files=True)
            emit({"review_audit": audit["review_audit"]})
        elif args.command == "process":
            result = app.process(vars(args))
            emit({"export": result["export"], "candidate_count": len(result["candidates"]),
                  "warnings": result["warnings"]})
        elif args.command == "local-sites":
            emit(app.local_sites())
        elif args.command == "migrate":
            emit(app.migrate(args.source, args.site, args.apply))
        elif args.command == "download":
            with app.executor:
                job = app.start_download(args.plan_id)
            job = app.job(job["job_id"])
            emit(job)
            if job["status"] != "completed":
                sys.exit(1)
        elif args.command in {"review", "annotate"}:
            record = json.loads(args.json_file.read_text(encoding="utf-8-sig"))
            if not isinstance(record, dict):
                raise ValueError("Expected a JSON object")
            if args.command == "review":
                saved = app.save_review(record)["review"]
                emit({"review": {key: saved[key] for key in ("id", "site", "roi", "source", "filename", "state")}})
            else:
                from .annotations import share_row
                emit(share_row(app.save_label(record)))
        elif args.command == "export-labels":
            print(app.annotations.export_csv(share=not args.private, site=args.site, roi=args.roi,
                                             year=args.year, source=args.source))
    except (ValueError, OSError, KeyError, RuntimeError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        if app is not None:
            app.executor.shutdown(wait=True)
