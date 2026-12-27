"""Tiny CMR and transport fixtures, with real planning, storage and extraction."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tarfile
from time import monotonic, sleep

from PIL import Image
import pytest
import requests

from phenocam_grits.client import DiscoveryError, PhenoCamClient, V3_PRODUCTS
from phenocam_grits.downloads import Downloader
from phenocam_grits.pipeline import Pipeline


SITE = "farm_east"
ARGS = dict(source="ornl_v3", site=SITE, roi="AG_1000", start_date="2021-09-01", end_date="2021-09-02",
            products=["images", "gcc_1day"])
TABLE = b"date,gcc_90\n2021-09-01,0.43\n2021-09-02,0.45\n"
CSV = "farm_east_AG_1000_1day.csv"
ARCHIVE = "farm_east_2021_09.tar.gz"


def granule(product, name, content):
    _, prefix = V3_PRODUCTS[product]
    link = f"https://data.ornldaac.earthdata.nasa.gov/protected/global_vegetation/{prefix}/data/{name}"
    info = {"Checksum": {"Algorithm": "SHA-256", "Value": sha256(content).hexdigest()}, "SizeInBytes": len(content)}
    return {"meta": {"concept-id": "G1-TEST"}, "umm": {
        "GranuleUR": prefix + "." + name,
        "DataGranule": {"ArchiveAndDistributionInformation": [info]},
        "RelatedUrls": [{"Type": "GET DATA", "URL": link}],
    }}


def catalog(products):
    def cmr(url, params):
        if url.endswith("collections.json"):
            doi = params["doi"]
            key, = [p for p, (d, _) in V3_PRODUCTS.items() if d == doi]
            short = V3_PRODUCTS[key][1] + "_" + doi.split("/")[-1]
            return {"feed": {"entry": [{"id": key, "short_name": short, "version_id": "3"}]}}
        assert url.endswith("granules.umm_json")
        assert params["granule_ur"] == "*.farm_east_*"
        items = products[params["collection_concept_id"]]
        # One item per page to exercise the multi-page path.
        page = params["page_num"]
        return {"hits": len(items), "items": items[page - 1:page]}
    return cmr


def tiny_month():
    jpeg = BytesIO()
    Image.new("RGB", (12, 8), (120, 165, 120)).save(jpeg, format="JPEG")
    buf = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buf) as tf:
        for day in ("01", "02", "03"):
            info = tarfile.TarInfo(f"folder/{SITE}_2021_09_{day}_120000.jpg")
            info.size = len(jpeg.getvalue())
            tf.addfile(info, BytesIO(jpeg.getvalue()))
    return buf.getvalue()


def finished(app, plan):
    job = app.start_download(plan["plan_id"])
    deadline = monotonic() + 10
    while job["status"] in {"queued", "running"}:
        assert monotonic() < deadline
        sleep(0.02)
        job = app.job(job["job_id"])
    return job


def test_verified_monthly_download_reuse_and_selective_repair(tmp_path, monkeypatch):
    app = Pipeline(tmp_path)
    archive = tiny_month()
    catalog_rows = {
        "imagery": [granule("imagery", "farm_east_2021_08.tar.gz", archive),
                    granule("imagery", ARCHIVE, archive)],
        "phenology": [granule("phenology", "farm_east2_AG_1000_1day.csv", TABLE),
                      granule("phenology", CSV, TABLE)],
    }
    monkeypatch.setattr(app.client, "_json", catalog(catalog_rows))
    calls = []

    def get(self, url, **kwargs):
        name = url.rsplit("/", 1)[1]
        content = {CSV: TABLE, ARCHIVE: archive}[name]
        calls.append(name)
        r = requests.Response()
        r.status_code, r.url, r.raw = 200, url, BytesIO(content)
        return r

    monkeypatch.setattr(Downloader, "_session_for", lambda self, url: self.session)
    monkeypatch.setattr(requests.Session, "get", get)
    try:
        plan = app.plan(ARGS)
        assert [f["filename"] for f in plan["files"]] == [CSV, ARCHIVE]
        assert plan["files"][1]["time_end"] == "2021-09-30"
        assert plan["unknown_size_count"] == 0
        job = finished(app, plan)
        assert job["status"] == "completed", job["errors"]
        assert job["downloaded_bytes"] == plan["known_size_bytes"] == len(TABLE) + len(archive)
        assert job["extracted_images"] == 2
        result = app.process(ARGS)
        assert len(result["series"]) == len(result["images"]) == 2
        photo = Path(result["images"][0]["path"])
        content = photo.read_bytes()
        modified = photo.stat().st_mtime_ns
        manifest = tmp_path / "ornl_v3" / SITE / "manifest.json"
        original_receipt = manifest.read_bytes()
        again = finished(app, plan)
        assert manifest.read_bytes() == original_receipt
        assert again["downloaded_bytes"] == 0 and again["reused_files"] == 2
        assert again["extracted_images"] == 0 and again["reused_images"] == 2
        assert photo.stat().st_mtime_ns == modified
        photo.write_bytes(b"broken")
        repaired = finished(app, plan)
        assert repaired["reused_images"] == repaired["extracted_images"] == 1
        assert photo.read_bytes() == content and calls == [CSV, ARCHIVE]
        assert app.migrate("ornl_v3", SITE)["verified"] == 4
        with pytest.raises(ValueError, match="2023"):
            app.plan({**ARGS, "end_date": "2024-01-01"})
    finally:
        app.executor.shutdown()


@pytest.mark.parametrize("issue", ["untrusted_link", "missing_hash", "wrong_product", "truncated", "duplicate"])
def test_invalid_inventory_cannot_become_a_download_plan(monkeypatch, issue):
    client = PhenoCamClient()
    row = granule("phenology", CSV, TABLE)
    umm = row["umm"]
    if issue == "untrusted_link":
        umm["RelatedUrls"][0]["URL"] = "https://example.org/data/" + CSV
    elif issue == "missing_hash":
        umm["DataGranule"]["ArchiveAndDistributionInformation"][0].pop("Checksum")
    elif issue == "wrong_product":
        umm["GranuleUR"] = "PhenoCam_V2." + CSV
    respond = catalog({"phenology": [row, row] if issue == "duplicate" else [row]})

    def response(url, params):
        data = respond(url, params)
        if issue == "truncated" and "hits" in data:
            data["hits"] = 2
        return data

    monkeypatch.setattr(client, "_json", response)
    with pytest.raises(DiscoveryError):
        client.query_v3_granules("phenology", SITE, ARGS["start_date"], ARGS["end_date"])


def test_permission_failure_does_not_hit_each_protected_file(tmp_path, monkeypatch):
    app = Pipeline(tmp_path)
    rows = [granule("phenology", CSV, TABLE), granule("phenology", "farm_east_meta.txt", b"metadata")]
    monkeypatch.setattr(app.client, "_json", catalog({"phenology": rows}))

    def no_access(*args):
        raise PermissionError("Earthdata authentication required")

    monkeypatch.setattr(Downloader, "_session_for", no_access)
    try:
        plan = app.plan({**ARGS, "products": ["gcc_1day"]})
        job = finished(app, plan)
        assert job["status"] == "partial" and job["total"] == 2 and job["done"] == 1
        assert len(job["errors"]) == 1 and job["downloaded_bytes"] == 0
        assert not app.manifest("ornl_v3", SITE)["files"]
    finally:
        app.executor.shutdown()
