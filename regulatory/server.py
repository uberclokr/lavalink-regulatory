"""Flask application: JSON API + static single-page frontend.

Deployment contract mirrors SpectMap: bind the private interface only, no
public vhost. Reads are open to whoever can reach the bind address; the
compile trigger and checklist writes honor the optional shared-secret token
(X-Api-Token), falling back to loopback-only when no token is set."""

import hmac
import json
import logging
import re
import threading
from datetime import date
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from . import filings
from .config import load_config
from .crm import CrmClient, FileCrmSource
from .cycles import cycle_for, load_obligations, next_cycles, obligation_deadlines
from .pipeline import STEPS, compile_cycle, recheck_cycle
from .plans import load_plans, tier_speeds
from .spectmap_client import FileSpectmapSource, SpectmapClient

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"

AS_OF_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FILE_RE = re.compile(r"^[\w.\-]+$")


def create_app(config_path: str | None = None) -> Flask:
    config = load_config(config_path)
    app = Flask(__name__, static_folder=None)

    registry = load_plans(config["data"]["plans_file"])
    obligations = load_obligations(config["data"]["obligations_file"])

    # ---- sources ------------------------------------------------------
    crm_cfg = config["uisp_crm"]
    if crm_cfg.get("app_key"):
        crm_source = CrmClient(crm_cfg["url"], crm_cfg["app_key"],
                               verify_ssl=crm_cfg.get("verify_ssl", True))
        crm_kind = "uisp-crm"
    else:
        crm_source = FileCrmSource(config["data"]["demo_clients"],
                                   config["data"]["demo_services"])
        crm_kind = "demo"

    sm_cfg = config["spectmap"]
    if sm_cfg.get("url") == "demo":
        spectmap = FileSpectmapSource(config["data"]["demo_coverage_dir"])
        spectmap_kind = "demo"
    else:
        spectmap = SpectmapClient(sm_cfg["url"], sm_cfg.get("token", ""),
                                  timeout_s=sm_cfg.get("timeout_s", 900))
        spectmap_kind = sm_cfg["url"]

    def tracts_path() -> Path:
        configured = Path(config["data"]["tracts_file"])
        demo = ROOT / "data" / "demo_tracts.json"
        if not configured.exists() and demo.exists():
            return demo
        return configured

    # Absolute: send_from_directory resolves relative paths against the
    # package dir, not the process cwd.
    filings_dir = Path(config["data"]["filings_dir"]).resolve()

    # ---- compile job state --------------------------------------------
    job = {"lock": threading.Lock(), "running": False, "as_of": None,
           "step": None, "detail": "", "error": None, "result": None}

    def run_compile(as_of: str):
        def progress(step, detail=""):
            with job["lock"]:
                job["step"], job["detail"] = step, detail
        cfg = dict(config, data=dict(config["data"],
                                     tracts_file=str(tracts_path())))
        try:
            result = compile_cycle(cfg, registry, spectmap, crm_source,
                                   as_of, progress)
            with job["lock"]:
                job["result"], job["error"] = result, None
        except Exception as exc:  # surfaced to the UI, not swallowed
            log.exception("compile failed")
            with job["lock"]:
                job["error"] = str(exc)
        finally:
            with job["lock"]:
                job["running"] = False

    # ---- auth ----------------------------------------------------------
    def _authorized() -> bool:
        """Shared-secret gate for state-changing endpoints. The browser UI
        sends X-Api-Token (prompted once, kept in localStorage); with no
        token configured only loopback callers are served — safe for dev,
        useless to expose."""
        token = config["server"].get("api_token") or ""
        if token:
            supplied = request.headers.get("X-Api-Token", "")
            return hmac.compare_digest(supplied.encode(), token.encode())
        return (request.remote_addr or "") in ("127.0.0.1", "::1")

    def _bundle(as_of: str) -> Path | None:
        if not AS_OF_RE.match(as_of):
            return None
        return filings.bundle_dir(filings_dir, as_of)

    # ---- routes ---------------------------------------------------------
    @app.route("/")
    def index():
        return send_from_directory(STATIC_DIR, "index.html")

    @app.route("/static/<path:filename>")
    def static_files(filename):
        return send_from_directory(STATIC_DIR, filename)

    @app.route("/api/status")
    def api_status():
        today = date.today()
        current = cycle_for(today)
        directory = _bundle(current["as_of"])
        manifest = filings.read_manifest(directory) if directory else None
        provider = config["provider"]
        engineer = config["engineer"]
        return jsonify({
            "cycle": current,
            "upcoming": next_cycles(today),
            "deadlines": obligation_deadlines(obligations, today),
            "sources": {"crm": crm_kind, "spectmap": spectmap_kind,
                        "tracts": tracts_path().name
                        if tracts_path().exists() else None},
            # Base URL for deep links to client profiles in the CRM UI.
            "crm_url": (crm_cfg["url"].rstrip("/")
                        if crm_kind == "uisp-crm" else None),
            "compiled": manifest is not None,
            "generated_at": manifest.get("generated_at") if manifest else None,
            "provider_ready": bool(provider.get("frn")
                                   and provider.get("provider_id")),
            "engineer_ready": bool(engineer.get("name")),
            "tier_speeds": tier_speeds(registry),
            "plan_count": len(registry["plans"]),
        })

    @app.route("/api/plans")
    def api_plans():
        return jsonify(registry)

    @app.route("/api/cycles")
    def api_cycles():
        return jsonify(filings.list_cycles(filings_dir))

    @app.route("/api/compile", methods=["POST"])
    def api_compile():
        if not _authorized():
            return jsonify({"error": "authentication required"}), 401
        body = request.get_json(silent=True) or {}
        as_of = body.get("as_of") or cycle_for(date.today())["as_of"]
        if not AS_OF_RE.match(as_of):
            return jsonify({"error": "as_of must be YYYY-MM-DD"}), 400
        with job["lock"]:
            if job["running"]:
                return jsonify({"error": "compile already running"}), 409
            job.update(running=True, as_of=as_of, step=None, detail="",
                       error=None, result=None)
        threading.Thread(target=run_compile, args=(as_of,),
                         daemon=True).start()
        return jsonify({"started": True, "as_of": as_of})

    @app.route("/api/compile/status")
    def api_compile_status():
        with job["lock"]:
            return jsonify({k: job[k] for k in
                            ("running", "as_of", "step", "detail", "error",
                             "result")} | {"steps": STEPS})

    @app.route("/api/filings/<as_of>/manifest")
    def api_manifest(as_of):
        directory = _bundle(as_of)
        manifest = filings.read_manifest(directory) if directory else None
        if manifest is None:
            return jsonify({"error": "no bundle for this cycle"}), 404
        return jsonify(manifest)

    @app.route("/api/filings/<as_of>/file/<name>")
    def api_file(as_of, name):
        directory = _bundle(as_of)
        if directory is None or not FILE_RE.match(name) \
                or not (directory / name).exists():
            return jsonify({"error": "not found"}), 404
        return send_from_directory(directory, name, as_attachment=(
            request.args.get("dl") == "1"))

    @app.route("/api/checklist/<as_of>", methods=["GET", "POST"])
    def api_checklist(as_of):
        directory = _bundle(as_of)
        if directory is None:
            return jsonify({"error": "bad as_of"}), 400
        if request.method == "GET":
            return jsonify(filings.load_checklist(directory))
        if not _authorized():
            return jsonify({"error": "authentication required"}), 401
        body = request.get_json(silent=True) or {}
        if not body.get("id"):
            return jsonify({"error": "id required"}), 400
        return jsonify(filings.update_checklist(
            directory, body["id"], body.get("done"), body.get("note")))

    @app.route("/api/qa/<as_of>")
    def api_qa(as_of):
        directory = _bundle(as_of)
        path = directory / "qa_report.json" if directory else None
        if path is None or not path.exists():
            return jsonify({"error": "no QA report; compile first"}), 404
        return jsonify(json.loads(path.read_text()))

    @app.route("/api/qa/<as_of>/recheck", methods=["POST"])
    def api_qa_recheck(as_of):
        """Re-pull CRM data and re-run QA/477 against the archived
        footprints — clears warnings once the CRM/UISP fixes land."""
        if not _authorized():
            return jsonify({"error": "authentication required"}), 401
        directory = _bundle(as_of)
        if directory is None:
            return jsonify({"error": "bad as_of"}), 400
        with job["lock"]:
            if job["running"]:
                return jsonify({"error": "compile already running"}), 409
        cfg = dict(config, data=dict(config["data"],
                                     tracts_file=str(tracts_path())))
        try:
            result = recheck_cycle(cfg, registry, crm_source, as_of)
        except RuntimeError as exc:
            return jsonify({"error": str(exc)}), 404
        return jsonify({"subscribers": result["subscribers"],
                        "qa": result["qa"]["counts"],
                        "clean": result["qa"]["clean"],
                        "rechecked_at": result["manifest"]["rechecked_at"]})

    @app.route("/api/coverage/<as_of>/<tier>")
    def api_coverage(as_of, tier):
        directory = _bundle(as_of)
        if directory is None or not FILE_RE.match(tier):
            return jsonify({"error": "not found"}), 404
        path = directory / f"bdc_availability_{tier}.geojson"
        if not path.exists():
            return jsonify({"error": "not found"}), 404
        return jsonify(json.loads(path.read_text()))

    @app.route("/api/subscribers/<as_of>")
    def api_subscribers(as_of):
        """Subscriber points for the QA map layer (internal only)."""
        directory = _bundle(as_of)
        path = directory / "input_subscribers.json" if directory else None
        if path is None or not path.exists():
            return jsonify({"error": "no bundle for this cycle"}), 404
        data = json.loads(path.read_text())
        qa_path = directory / "qa_report.json"
        outside = set()
        if qa_path.exists():
            report = json.loads(qa_path.read_text())
            outside = {(o["client_id"], o["tier"]) for o in
                       report.get("subscribers_outside_footprint", [])}
        points = [{"lat": r["lat"], "lon": r["lon"], "tier": r["tier"],
                   "client_id": r["client_id"],
                   "outside": (r["client_id"], r["tier"]) in outside}
                  for r in data["records"] if r.get("lat") is not None]
        return jsonify(points)

    app.config["REGULATORY"] = config
    return app
