"""End-to-end pipeline + API tests against the bundled demo dataset."""

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def demo_app(tmp_path_factory):
    """App wired to demo sources with an isolated filings dir."""
    tmp = tmp_path_factory.mktemp("filings")
    config_path = tmp / "config.yaml"
    config_path.write_text(f"""
spectmap:
  url: demo
provider:
  name: "Ruby Valley Wireless"
  frn: "0000000000"
  provider_id: "999999"
engineer:
  name: "Demo Engineer"
  title: "Network Operator"
  qualifications: "Built and operates the demo network."
data:
  filings_dir: {tmp / 'filings'}
""")
    import os
    os.chdir(ROOT)  # demo data paths are repo-relative
    from regulatory.server import create_app
    app = create_app(str(config_path))
    app.config["TESTING"] = True
    return app


@pytest.fixture(scope="module")
def client(demo_app):
    return demo_app.test_client()


def compile_and_wait(client, as_of="2026-06-30"):
    response = client.post("/api/compile", json={"as_of": as_of})
    assert response.status_code == 200, response.get_json()
    import time
    for _ in range(600):
        job = client.get("/api/compile/status").get_json()
        if not job["running"]:
            assert job["error"] is None, job["error"]
            return job
        time.sleep(0.05)
    raise AssertionError("compile did not finish")


class TestPipeline:
    def test_compile_produces_bundle(self, client):
        job = compile_and_wait(client)
        result = job["result"]
        assert result["subscribers"] > 20
        assert set(result["tiers"]) == {"baseline", "wave"}

        manifest = client.get("/api/filings/2026-06-30/manifest").get_json()
        names = {f["name"] for f in manifest["files"]}
        assert {"bdc_availability_baseline.geojson",
                "bdc_availability_wave.geojson",
                "bdc_availability_summary.csv",
                "form477_subscriptions.csv",
                "methodology.html", "certification.html",
                "qa_report.json", "input_aps.geojson",
                "input_subscribers.json"} <= names

    def test_bdc_attributes(self, client):
        fc = client.get("/api/coverage/2026-06-30/wave").get_json()
        props = fc["features"][0]["properties"]
        assert props["technology"] == 70
        assert props["max_advertised_download_speed"] == 300
        assert props["max_advertised_upload_speed"] == 50
        assert props["low_latency"] == 1
        assert props["business_residential_code"] == "X"
        assert props["provider_name"] == "Ruby Valley Wireless"

    def test_qa_catches_demo_outlier(self, client):
        # Demo client 7 is deliberately placed outside the footprint.
        report = client.get("/api/qa/2026-06-30").get_json()
        outside_ids = {o["client_id"] for o in
                       report["subscribers_outside_footprint"]}
        assert 7 in outside_ids
        assert report["counts"]["missing_coords"] > 0

    def test_477_csv_well_formed(self, client):
        response = client.get(
            "/api/filings/2026-06-30/file/form477_subscriptions.csv")
        lines = response.get_data(as_text=True).strip().splitlines()
        assert lines[0].split(",")[0] == "census_tract"
        assert len(lines) > 1
        for line in lines[1:]:
            fields = line.split(",")
            assert fields[1] == "70"
            assert int(fields[6]) == int(fields[4]) + int(fields[5])

    def test_checklist_flow(self, client):
        items = client.get("/api/checklist/2026-06-30").get_json()
        compile_item = next(i for i in items if i["id"] == "compile")
        assert compile_item["done"] is True  # auto-checked by the pipeline

        response = client.post("/api/checklist/2026-06-30",
                               json={"id": "qa", "done": True,
                                     "note": "reviewed"})
        items = response.get_json()
        qa_item = next(i for i in items if i["id"] == "qa")
        assert qa_item["done"] is True and qa_item["note"] == "reviewed"

    def test_docs_mention_criteria(self, client):
        html = client.get(
            "/api/filings/2026-06-30/file/methodology.html").get_data(as_text=True)
        assert "0.6" in html and "Fresnel" in html
        assert "Ruby Valley Wireless" in html
        cert = client.get(
            "/api/filings/2026-06-30/file/certification.html").get_data(as_text=True)
        assert "Demo Engineer" in cert
        assert "ten business days" in cert

    def test_status_reflects_bundle(self, client):
        status = client.get("/api/status").get_json()
        assert status["provider_ready"] is True
        assert status["engineer_ready"] is True
        assert status["tier_speeds"]["wave"]["down_mbps"] == 300
        assert status["crm_url"] is None  # demo mode: no CRM deep links

    def test_subscriber_points_carry_client_id(self, client):
        points = client.get("/api/subscribers/2026-06-30").get_json()
        assert points and all("client_id" in p for p in points)

    def test_qa_recheck_refreshes_bundle(self, client):
        before = client.get("/api/filings/2026-06-30/manifest").get_json()
        response = client.post("/api/qa/2026-06-30/recheck")
        assert response.status_code == 200, response.get_json()
        body = response.get_json()
        assert "qa" in body and "rechecked_at" in body
        after = client.get("/api/filings/2026-06-30/manifest").get_json()
        # Compile provenance preserved; recheck stamped alongside it.
        assert after["generated_at"] == before["generated_at"]
        assert after.get("rechecked_at") == body["rechecked_at"]
        # QA report on disk matches the recheck response.
        report = client.get("/api/qa/2026-06-30").get_json()
        assert report["counts"] == body["qa"]

    def test_qa_recheck_requires_bundle(self, client):
        assert client.post("/api/qa/2031-06-30/recheck").status_code == 404

    def test_file_traversal_rejected(self, client):
        assert client.get(
            "/api/filings/2026-06-30/file/..%2Fconfig.yaml").status_code == 404
        assert client.get(
            "/api/filings/bad-date/manifest").status_code == 404
